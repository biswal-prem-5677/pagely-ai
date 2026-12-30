"""Hybrid retrieval: dense embeddings + BM25 fused with Reciprocal Rank Fusion, with
per-document diversity (for multi-document questions) and version-sibling expansion
(so conflicting document versions always surface together)."""
from __future__ import annotations

import logging
import math
import threading
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from . import db
from .config import settings
from .embeddings import get_embedder
from .text_utils import content_terms, tokenize

log = logging.getLogger("pagely.retrieval")

CUSTOMER_AUDIENCES = frozenset({"customer", "both"})
EMPLOYEE_AUDIENCES = frozenset({"customer", "internal", "both"})


@dataclass
class Hit:
    chunk_id: str
    doc_id: str
    filename: str
    title: str
    page: int
    section: str | None
    text: str
    version: str | None
    effective_date: str | None
    doc_status: str
    family: str | None
    audience: str
    expiry_date: str | None = None
    expired: bool = False
    kind: str = "file"
    dense: float = 0.0
    bm25: float = 0.0
    coverage: float = 0.0
    fused: float = 0.0
    relevance: float = 0.0
    rerank: float | None = None
    via: str = "query"   # query | sibling
    sid: str = ""        # S1, S2, ... assigned for the prompt


@dataclass
class RetrievalResult:
    hits: list[Hit] = field(default_factory=list)
    candidates: list[Hit] = field(default_factory=list)
    unknown_terms: list[str] = field(default_factory=list)
    best_relevance: float = 0.0
    passed: bool = False
    as_of: str | None = None
    later_versions: list[dict] = field(default_factory=list)  # versions that only take effect after `as_of`


class Index:
    def __init__(self, rows: list[dict], matrix: np.ndarray, embedder_name: str):
        self.rows = rows
        self.matrix = matrix
        self.embedder_name = embedder_name
        self.n = len(rows)
        self.doc_ids = np.array([r["doc_id"] for r in rows]) if rows else np.array([])
        self.tok_sets: list[set[str]] = []
        postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.dl = np.zeros(self.n, dtype=np.float32)
        for i, r in enumerate(rows):
            toks = tokenize(f"{r['title']} {r['section'] or ''} {r['text']}")
            self.tok_sets.append(set(toks))
            self.dl[i] = max(len(toks), 1)
            for t, c in Counter(toks).items():
                postings[t].append((i, c))
        self.avgdl = float(self.dl.mean()) if self.n else 1.0
        self.postings = {t: (np.array([a for a, _ in v]), np.array([b for _, b in v], dtype=np.float32)) for t, v in postings.items()}
        self.vocab = set(self.postings)
        self._masks: dict[frozenset, np.ndarray] = {}
        fam: dict[str, set[str]] = defaultdict(set)
        self.docs: dict[str, dict] = {}
        for r in rows:
            fam[r["family"] or r["doc_id"]].add(r["doc_id"])
            self.docs.setdefault(r["doc_id"], {k: r[k] for k in ("doc_id", "filename", "family", "effective_date", "expiry_date")})
        self.family_docs = fam
        self._inforce_cache: dict[str, tuple[set[str], list[dict]]] = {}

    def inforce(self, as_of: str) -> tuple[set[str], list[dict]]:
        """Documents that were in force on `as_of` (YYYY-MM-DD) and versions that only started later."""
        if as_of in self._inforce_cache:
            return self._inforce_cache[as_of]
        keep: set[str] = set()
        later: list[dict] = []
        by_fam: dict[str, list[dict]] = defaultdict(list)
        for d in self.docs.values():
            by_fam[d["family"] or d["doc_id"]].append(d)
        for members in by_fam.values():
            dated = [d for d in members if d["effective_date"]]
            keep.update(d["doc_id"] for d in members if not d["effective_date"])
            if dated:
                valid = [d for d in dated if d["effective_date"] <= as_of]
                if valid:
                    keep.add(max(valid, key=lambda d: d["effective_date"])["doc_id"])
                later += [{"doc_id": d["doc_id"], "filename": d["filename"], "effective_date": d["effective_date"]} for d in dated if d["effective_date"] > as_of]
        keep = {did for did in keep if not (self.docs[did]["expiry_date"] and self.docs[did]["expiry_date"] < as_of)}
        self._inforce_cache[as_of] = (keep, later)
        return keep, later

    def mask(self, audiences: frozenset[str]) -> np.ndarray:
        if audiences not in self._masks:
            self._masks[audiences] = np.array([r["audience"] in audiences for r in self.rows], dtype=bool)
        return self._masks[audiences]

    def bm25(self, terms: list[str], k1: float = 1.5, b: float = 0.75) -> np.ndarray:
        scores = np.zeros(self.n, dtype=np.float32)
        for t in terms:
            p = self.postings.get(t)
            if p is None:
                continue
            idx, tf = p
            df = len(idx)
            idf = math.log(1 + (self.n - df + 0.5) / (df + 0.5))
            scores[idx] += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * self.dl[idx] / self.avgdl))
        return scores


# ---------------------------------------------------------------- index cache
_lock = threading.Lock()
_cache: dict = {"version": None, "embedder": None, "index": None}


def _load_index(emb) -> Index:
    with db.connect() as c:
        rows = [
            dict(r)
            for r in c.execute(
                """SELECT c.id AS chunk_id, c.doc_id, c.page, c.section, c.text, c.embedding,
                          d.filename, d.title, d.version, d.effective_date, d.status AS doc_status,
                          d.family, d.audience, d.expiry_date, d.kind
                   FROM chunks c JOIN documents d ON d.id=c.doc_id
                   WHERE d.processing_status='ready' ORDER BY d.id, c.idx"""
            ).fetchall()
        ]
    if rows:
        matrix = np.vstack([np.frombuffer(r.pop("embedding"), dtype=np.float32) for r in rows])
    else:
        matrix = np.zeros((0, 1), dtype=np.float32)
    return Index(rows, matrix, emb.name)


def get_index() -> Index:
    emb = get_embedder()
    with _lock:
        stored = db.get_meta("embedder")
        if stored and stored != emb.name:
            from .ingest import reindex_all

            reindex_all()
        v = (str(settings().db_path), db.kb_version())          # a different workspace or any change means a new index
        if _cache["index"] is None or _cache["version"] != v or _cache["embedder"] != emb.name:
            _cache.update(index=_load_index(emb), version=v, embedder=emb.name)
        return _cache["index"]


def invalidate_cache() -> None:
    with _lock:
        _cache.update(version=None, index=None)


# ---------------------------------------------------------------- search
def _row_to_hit(r: dict) -> Hit:
    return Hit(
        chunk_id=r["chunk_id"], doc_id=r["doc_id"], filename=r["filename"], title=r["title"] or r["filename"],
        page=r["page"], section=r["section"], text=r["text"], version=r["version"], effective_date=r["effective_date"],
        doc_status=r["doc_status"], family=r["family"], audience=r["audience"], expiry_date=r["expiry_date"],
        expired=bool(r["expiry_date"] and r["expiry_date"] < date.today().isoformat()), kind=r["kind"] or "file",
    )


def _search_one(index: Index, emb, qtext: str, qvec: np.ndarray, allowed: frozenset[str], restrict: set[str] | None, n: int = 40) -> dict[int, Hit]:
    if index.n == 0:
        return {}
    mask = index.mask(allowed).copy()
    if restrict is not None:
        mask &= np.isin(index.doc_ids, list(restrict))
    if not mask.any():
        return {}
    terms = content_terms(qtext)
    dense = index.matrix @ qvec
    lex = index.bm25(terms)
    dense_m = np.where(mask, dense, -np.inf)
    lex_m = np.where(mask & (lex > 0), lex, -np.inf)
    d_rank = {int(i): r for r, i in enumerate(np.argsort(-dense_m)[:n]) if np.isfinite(dense_m[i])}
    l_rank = {int(i): r for r, i in enumerate(np.argsort(-lex_m)[:n]) if np.isfinite(lex_m[i])}
    out: dict[int, Hit] = {}
    tset = set(terms)
    for i in set(d_rank) | set(l_rank):
        h = _row_to_hit(index.rows[i])
        h.dense = float(dense[i])
        h.bm25 = float(lex[i])
        h.coverage = (len(tset & index.tok_sets[i]) / len(tset)) if tset else 0.0
        h.fused = (1 / (60 + d_rank[i]) if i in d_rank else 0) + (1 / (60 + l_rank[i]) if i in l_rank else 0)
        h.relevance = float(min(max(h.dense, 0) / (min_dense(emb) * 2.5), 1.0) * 0.7 + 0.3 * h.coverage)
        out[i] = h
    return out


def min_dense(emb) -> float:
    """Relevance threshold: MIN_DENSE env override, else the embedder's default (see scripts/calibrate.py)."""
    return settings().min_dense or emb.min_dense


def _passes_gate(h: Hit, emb) -> bool:
    return h.dense >= min_dense(emb) or h.coverage >= 0.5


_reranker = {"name": None, "model": None}


def _rerank(query: str, hits: list[Hit]) -> None:
    """Optional cross-encoder re-ranking (RERANKER=<model name>). Failure to load never breaks retrieval."""
    name = settings().reranker
    if not name or len(hits) < 2:
        return
    try:
        if _reranker["name"] != name:
            from sentence_transformers import CrossEncoder

            _reranker.update(name=name, model=CrossEncoder(name))
        scores = _reranker["model"].predict([(query, h.text) for h in hits])
        for h, sc in zip(hits, scores):
            h.rerank = float(sc)
        hits.sort(key=lambda h: -(h.rerank if h.rerank is not None else -1e9))
    except Exception as e:  # pragma: no cover - depends on optional model
        log.warning("Reranker unavailable (%s); continuing without it.", e)
        _reranker.update(name=name, model=None)


def retrieve(queries: list[str], allowed: frozenset[str] = CUSTOMER_AUDIENCES, top_k: int | None = None, as_of: str | None = None) -> RetrievalResult:
    s = settings()
    top_k = top_k or s.top_k
    emb = get_embedder()
    index = get_index()
    queries = [q for q in dict.fromkeys(q.strip() for q in queries if q and q.strip())]
    res = RetrievalResult(as_of=as_of)
    if not queries or index.n == 0:
        return res
    inforce: set[str] | None = None
    if as_of:
        inforce, res.later_versions = index.inforce(as_of)

    vecs = emb.encode(queries)
    merged: dict[int, Hit] = {}
    for q, v in zip(queries, vecs):
        for i, h in _search_one(index, emb, q, v, allowed, inforce).items():
            if i not in merged or h.fused > merged[i].fused:
                merged[i] = h
    # unknown terms (not in corpus vocabulary) -> signals out-of-scope questions
    qterms = [t for q in queries[:1] for t in content_terms(q)]

    def known(t: str) -> bool:
        if t in index.vocab:
            return True
        return len(t) >= 4 and any(v.startswith(t) or (len(v) >= 4 and t.startswith(v)) for v in index.vocab)  # exam ~ examination

    res.unknown_terms = [t for t in qterms if len(t) >= 3 and not known(t)]

    cands = sorted(merged.values(), key=lambda h: h.fused, reverse=True)
    res.candidates = cands[:20]
    good = [h for h in cands if _passes_gate(h, emb)]
    _rerank(queries[0], good)
    res.best_relevance = max((h.relevance for h in cands), default=0.0)
    if not good:
        return res
    res.passed = True

    # ---- diversity: best chunk of the top-N documents first, then fill by score (<=3 per doc)
    selected: list[Hit] = []
    seen_docs: set[str] = set()
    for h in good:
        if h.doc_id not in seen_docs and len(seen_docs) < 4:
            selected.append(h)
            seen_docs.add(h.doc_id)
    per_doc = Counter(h.doc_id for h in selected)
    for h in good:
        if len(selected) >= top_k:
            break
        if h in selected or per_doc[h.doc_id] >= 3:
            continue
        selected.append(h)
        per_doc[h.doc_id] += 1

    # ---- version-sibling expansion: surface other versions of the same document family
    sel_ids = {h.chunk_id for h in selected}
    sib_docs: set[str] = set()
    for h in list(selected):
        for did in index.family_docs.get(h.family or h.doc_id, set()):
            if did != h.doc_id:
                sib_docs.add(did)
    sib_docs -= {h.doc_id for h in selected}
    if inforce is not None:
        sib_docs &= inforce
    if sib_docs:
        for q, v in zip(queries, vecs):
            found = sorted(_search_one(index, emb, q, v, allowed, sib_docs).values(), key=lambda x: x.fused, reverse=True)
            added = Counter()
            for h in found:
                if h.chunk_id in sel_ids or added[h.doc_id] >= 2:
                    continue
                if h.dense >= min_dense(emb) * 0.7 or h.coverage >= 0.34:
                    h.via = "sibling"
                    selected.append(h)
                    sel_ids.add(h.chunk_id)
                    added[h.doc_id] += 1

    selected.sort(key=lambda h: (-h.fused if h.via == "query" else 0, h.doc_id, h.page))
    # group chunks of the same document together while keeping the best-scoring doc first
    order = {}
    for h in selected:
        order.setdefault(h.doc_id, len(order))
    selected.sort(key=lambda h: (order[h.doc_id], h.page))
    for i, h in enumerate(selected, start=1):
        h.sid = f"S{i}"
        if as_of:
            h.doc_status = "in_force"  # status is relative to the requested date
            h.expired = False
    res.hits = selected
    return res
