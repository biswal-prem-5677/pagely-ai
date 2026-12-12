"""Knowledge Health: finds what is wrong with a knowledge base *before* customers do.

Every finding names the rule that produced it and points at evidence (document + quote), so an owner can
verify it in seconds. Contradiction findings are *candidates* found by comparing similar sentences that carry
different numbers – a prompt to review, not a verdict.

Status rule: any critical issue -> "at_risk"; else any warning -> "needs_attention"; else "healthy".
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta

from . import analytics, db
from .config import settings
from .ingest import _is_heading
from .text_utils import numbers_in, split_sentences, tokenize

META_LINE = re.compile(r"^(policy id|document id|version|effective date|audience|approved by|valid until|expires|review by|next review)\b", re.I)

RULES = [
    ("critical", "Failed or unreadable documents; text that tries to instruct the AI (prompt injection); documents past their valid-until date."),
    ("warning", "Review date passed or no review date and effective date older than the review window; possible contradictions between documents; "
                "near-duplicate documents; sensitive identifiers in documents; versions that cannot be ordered; recurring unanswered questions."),
    ("info", "Older versions kept for history; documents without version/effective date; documents never cited."),
]


@dataclass
class Issue:
    severity: str
    code: str
    title: str
    detail: str
    doc: str | None = None
    doc_id: str | None = None
    action: str = ""
    evidence: list[dict] = field(default_factory=list)


@dataclass
class HealthReport:
    status: str
    issues: list[Issue]
    stats: dict
    checked_on: str

    def counts(self) -> dict:
        c = Counter(i.severity for i in self.issues)
        return {"critical": c.get("critical", 0), "warning": c.get("warning", 0), "info": c.get("info", 0)}

    def to_dict(self) -> dict:
        return {"status": self.status, "counts": self.counts(), "stats": self.stats, "checked_on": self.checked_on, "issues": [asdict(i) for i in self.issues]}


def _chunks_by_doc() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    with db.connect() as c:
        for r in c.execute("SELECT doc_id, page, text FROM chunks ORDER BY doc_id, idx"):
            out[r["doc_id"]].append(dict(r))
    return out


def _shingles(text: str, k: int = 5) -> set[tuple]:
    body = "\n".join(l for l in text.splitlines() if not META_LINE.match(l.strip()))
    toks = tokenize(body, keep_stop=True)
    return {tuple(toks[i : i + k]) for i in range(max(len(toks) - k + 1, 0))}


def _sentences(docs: list[dict], chunks: dict[str, list[dict]]) -> list[dict]:
    out = []
    for d in docs:
        for ch in chunks.get(d["id"], []):
            for line in ch["text"].splitlines():
                if _is_heading(line) or META_LINE.match(line.strip()):
                    continue
                for sent in split_sentences(line):
                    nums = numbers_in(sent)
                    toks = {t for t in tokenize(sent) if not t.isdigit()}
                    if nums and len(toks) >= 4:
                        out.append({"doc": d, "page": ch["page"], "text": sent, "nums": nums, "toks": toks})
    return out


def find_contradictions(docs: list[dict], chunks: dict[str, list[dict]], limit: int = 10, min_jaccard: float = 0.5) -> list[tuple[float, dict, dict]]:
    sents = _sentences([d for d in docs if d["status"] != "superseded"], chunks)[:5000]
    index: dict[str, list[int]] = defaultdict(list)
    for i, s in enumerate(sents):
        for t in s["toks"]:
            index[t].append(i)
    found: list[tuple[float, dict, dict]] = []
    seen: set[tuple[int, int]] = set()
    for i, a in enumerate(sents):
        shared: Counter = Counter()
        for t in a["toks"]:
            if len(index[t]) <= 60:  # skip ubiquitous terms
                shared.update(j for j in index[t] if j > i)
        for j, n in shared.items():
            b = sents[j]
            if n < 3 or a["doc"]["id"] == b["doc"]["id"] or (a["doc"]["family"] or a["doc"]["id"]) == (b["doc"]["family"] or b["doc"]["id"]):
                continue
            jac = len(a["toks"] & b["toks"]) / len(a["toks"] | b["toks"])
            if jac < min_jaccard or a["nums"] == b["nums"] or a["nums"] <= b["nums"] or b["nums"] <= a["nums"]:
                continue
            if (i, j) not in seen:
                seen.add((i, j))
                found.append((jac, a, b))
    found.sort(key=lambda x: -x[0])
    return found[:limit]


def audit(today: date | None = None) -> HealthReport:
    s = settings()
    today = today or date.today()
    iso = today.isoformat()
    docs_all = db.list_documents()
    docs = [d for d in docs_all if d["processing_status"] == "ready"]
    chunks = _chunks_by_doc()
    issues: list[Issue] = []

    families: dict[str, list[dict]] = defaultdict(list)
    for d in docs:
        families[d["family"] or d["id"]].append(d)

    for d in docs_all:
        if d["processing_status"] == "failed":
            issues.append(Issue("critical", "failed", "Document could not be processed", d["error"] or "Unknown error", d["filename"], d["id"],
                                "Fix the file (or export a text-based PDF) and upload it again."))

    for d in docs:
        name = d["filename"]
        for f in json.loads(d["flags"] or "[]"):
            if f["code"] == "prompt_injection":
                issues.append(Issue("critical", "prompt_injection", "Text that looks like instructions to an AI", "Documents are treated as data, "
                                    "but this text should not be in a knowledge base.", name, d["id"], "Remove the passage and re-upload.",
                                    [{"filename": name, "page": None, "quote": f["detail"]}]))
            elif f["code"] == "sensitive_identifiers":
                issues.append(Issue("warning", "sensitive_identifiers", "Possible personal identifiers in this document", f["detail"], name, d["id"],
                                    "Confirm these values are meant to be searchable by everyone with access, or remove them."))
            elif f["code"] == "low_text":
                issues.append(Issue("warning", "low_text", "Very little text extracted", f["detail"], name, d["id"],
                                    "If this is a scan, run OCR first and upload the text-based PDF."))
        if d["expiry_date"] and d["expiry_date"] < iso:
            issues.append(Issue("critical", "expired", "Document is past its valid-until date", f"Valid until {d['expiry_date']}, but it is still used to answer questions.",
                                name, d["id"], "Replace it with the current version or delete it."))
        if d["status"] != "superseded" and d["kind"] != "faq":
            if d["review_by"]:
                if d["review_by"] < iso:
                    issues.append(Issue("warning", "review_overdue", "Review date has passed", f"Review was due {d['review_by']}.", name, d["id"],
                                        "Re-read the document, then upload the reviewed version with a new review date."))
            else:
                anchor = d["effective_date"] or (datetime.fromtimestamp(d["uploaded_at"]).date().isoformat() if d["uploaded_at"] else None)
                if anchor and anchor < (today - timedelta(days=s.review_days)).isoformat():
                    issues.append(Issue("warning", "possibly_stale", "Not reviewed for over a year", f"No review date; {'effective' if d['effective_date'] else 'uploaded'} {anchor}.",
                                        name, d["id"], "Add a 'Review by:' line to the document header after confirming it is still correct."))
            if not d["version"] and not d["effective_date"]:
                issues.append(Issue("info", "no_metadata", "No version or effective date", "Answers cannot say which version applies.", name, d["id"],
                                    "Add 'Policy ID:', 'Version:' and 'Effective date:' lines at the top."))
        if d["status"] == "superseded":
            newest = max(families[d["family"] or d["id"]], key=lambda m: (m["effective_date"] or "", m["version"] or ""))
            issues.append(Issue("info", "superseded_kept", "Older version kept", f"Superseded by {newest['filename']}. Customers asking about this topic will see a conflict notice.",
                                name, d["id"], "Keep for history and 'as of date' answers, or delete if you never need them."))

    for fam, members in families.items():
        if len(members) > 1 and any(m["status"] == "undated" for m in members):
            issues.append(Issue("warning", "unorderable_versions", "Versions cannot be ordered", "These documents look like versions of the same document but have no version or effective date: "
                                + ", ".join(m["filename"] for m in members), members[0]["filename"], members[0]["id"], "Add 'Version:' and 'Effective date:' headers."))

    # near-duplicates (different families)
    sh = {d["id"]: _shingles(" ".join(c["text"] for c in chunks.get(d["id"], []))) for d in docs}
    ids = list(sh)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = sh[ids[i]], sh[ids[j]]
            if len(a) < 20 or len(b) < 20:
                continue
            da, db_ = next(d for d in docs if d["id"] == ids[i]), next(d for d in docs if d["id"] == ids[j])
            if (da["family"] or da["id"]) == (db_["family"] or db_["id"]):
                continue
            jac = len(a & b) / len(a | b)
            if jac >= 0.85:
                issues.append(Issue("warning", "duplicate", "Near-duplicate documents", f"{da['filename']} and {db_['filename']} share {jac:.0%} of their wording.",
                                    da["filename"], da["id"], "Keep one; duplicates make answers cite the same rule twice."))

    for jac, a, b in find_contradictions(docs, chunks):
        issues.append(Issue("warning", "contradiction", "Possible contradiction between documents",
                            f"Similar statements with different figures ({', '.join(sorted(a['nums']))} vs {', '.join(sorted(b['nums']))}). Review which is right.",
                            a["doc"]["filename"], a["doc"]["id"], "Correct one document, or add the missing context to both.",
                            [{"filename": a["doc"]["filename"], "page": a["page"], "quote": a["text"]}, {"filename": b["doc"]["filename"], "page": b["page"], "quote": b["text"]}]))

    summ = analytics.summary()
    if not summ.get("empty"):
        for g in summ["gaps"]:
            issues.append(Issue("warning", "knowledge_gap", f"People keep asking about “{g['topic']}”", f"{g['count']} unanswered questions. Examples: " + "; ".join(g["examples"]),
                                None, None, "Write an answer on the Insights page – it is added as a citable document."))
        cited = {f for v in analytics.load_queries()["cited_docs"].dropna() for f in json.loads(v)} if summ["total"] >= 20 else None
        if cited is not None:
            for d in docs:
                if d["status"] != "superseded" and d["filename"] not in cited:
                    issues.append(Issue("info", "unused", "Never cited in answers", f"{summ['total']} questions logged, none cited this document.", d["filename"], d["id"],
                                        "Check it is relevant, well-titled and not duplicated elsewhere."))

    order = {"critical": 0, "warning": 1, "info": 2}
    issues.sort(key=lambda i: (order[i.severity], i.code, i.doc or ""))
    status = "at_risk" if any(i.severity == "critical" for i in issues) else "needs_attention" if any(i.severity == "warning" for i in issues) else "healthy"
    stats = {"documents": len(docs), "families": len(families), "versioned_families": sum(1 for m in families.values() if len(m) > 1),
             "pages": sum(d["pages"] or 0 for d in docs), "chunks": sum(d["chunks"] or 0 for d in docs), "faq_entries": sum(1 for d in docs if d["kind"] == "faq")}
    return HealthReport(status, issues, stats, iso)
