"""Document ingestion: extract -> detect metadata -> chunk (page-aware) -> embed -> store."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import re
import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np

from . import db
from .config import settings
from .embeddings import get_embedder
from .text_utils import split_sentences

log = logging.getLogger("pagely.ingest")

SUPPORTED = {".pdf", ".txt", ".md", ".docx", ".csv"}
AUDIENCES = ("customer", "internal", "both")


class IngestError(Exception):
    pass


class DuplicateDocument(IngestError):
    def __init__(self, doc_id: str, filename: str):
        super().__init__(f"This exact file is already indexed as '{filename}'.")
        self.doc_id = doc_id
        self.filename = filename


# ------------------------------------------------------------------ extraction
def _pdf_pages(path: Path) -> list[str]:
    from .pdf_view import fitz_module

    fz = fitz_module()
    if fz is not None:
        with fz.open(path) as pdf:
            return [p.get_text("text", sort=True) for p in pdf]
    from pypdf import PdfReader

    return [(p.extract_text() or "") for p in PdfReader(str(path)).pages]


def _paginate(text: str, size: int = 3000) -> list[str]:
    if "\f" in text:
        return [p for p in text.split("\f")]
    paras, pages, cur = re.split(r"\n\s*\n", text), [], ""
    for p in paras:
        if cur and len(cur) + len(p) > size:
            pages.append(cur)
            cur = ""
        cur += p + "\n\n"
    if cur.strip():
        pages.append(cur)
    return pages or [""]


def _docx_pages(path: Path) -> list[str]:
    import docx

    d = docx.Document(str(path))
    lines: list[str] = []
    for p in d.paragraphs:
        if not p.text.strip():
            lines.append("")
        elif p.style is not None and p.style.name.lower().startswith(("heading", "title")):
            lines.append(p.text.strip())
        else:
            lines.append(p.text.strip())
    for t in d.tables:
        for row in t.rows:
            lines.append(" | ".join(c.text.strip() for c in row.cells))
    return _paginate("\n".join(lines))


def _csv_pages(path: Path) -> list[str]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    rows = list(csv.DictReader(io.StringIO(raw)))
    if not rows:
        raise IngestError("The CSV file has no rows.")
    cols = list(rows[0].keys())
    qcol = next((c for c in cols if "question" in c.lower() or c.lower() == "q"), None)
    acol = next((c for c in cols if "answer" in c.lower() or c.lower() == "a"), None)
    units = []
    for r in rows:
        if qcol and acol:
            units.append(f"Q: {r[qcol].strip()}\nA: {r[acol].strip()}")
        else:
            units.append("; ".join(f"{k}: {v}" for k, v in r.items() if v))
    pages = ["\n\n".join(units[i : i + 40]) for i in range(0, len(units), 40)]
    return pages


_BULLET_GLYPHS = re.compile(r"^[ \t]*[\x7f\u25CF\u25AA\u25E6\u2023\u2043\uf0b7\uf0a7\uf076]\s*", re.M)


def _normalize_page(text: str) -> str:
    """Unify bullet glyphs that PDF fonts export as odd code points; drop NULs."""
    return _BULLET_GLYPHS.sub("\u2022 ", text.replace("\x00", ""))


def extract_pages(path: Path) -> list[str]:
    pages = _extract_raw(path)
    pages = [_normalize_page(p) for p in pages]
    if not any(p.strip() for p in pages):
        raise IngestError("No extractable text found (scanned PDF? OCR is not enabled in this build).")
    return pages


def _extract_raw(path: Path) -> list[str]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        pages = _pdf_pages(path)
    elif ext in (".txt", ".md"):
        pages = _paginate(path.read_text(encoding="utf-8", errors="replace"))
    elif ext == ".docx":
        pages = _docx_pages(path)
    elif ext == ".csv":
        pages = _csv_pages(path)
    else:
        raise IngestError(f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(SUPPORTED))}")
    return pages


# ------------------------------------------------------------------ metadata
_DATE_FORMATS = ["%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y", "%d/%m/%Y", "%d-%m-%Y", "%B %Y"]


def parse_date(s: str) -> str | None:
    s = re.sub(r"\bSept\b", "Sep", s.strip().strip("."))
    for f in _DATE_FORMATS:
        try:
            return datetime.strptime(s, f).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _norm_family(stem: str) -> str:
    toks = re.split(r"[\s_\-\.]+", stem.lower())
    drop = {"old", "new", "current", "updated", "update", "final", "latest", "copy", "draft", "superseded", "previous", "prev", "revised"}
    keep = [t for t in toks if t and t not in drop and not re.fullmatch(r"(19|20)\d{2}", t) and not re.fullmatch(r"v?\d+(\.\d+)*", t)]
    return "_".join(keep) or stem.lower()


def detect_metadata(filename: str, pages: list[str]) -> dict:
    head = "\n".join(pages[:2])[:4000]
    lines = [l.strip() for l in head.splitlines() if l.strip()]

    def grab(pattern: str) -> str | None:
        m = re.search(pattern, head, re.I | re.M)
        return m.group(1).strip() if m else None

    pid = grab(r"^\s*(?:policy|document)\s*id\s*[:\-]\s*(.+)$")
    version = grab(r"^\s*version\s*[:\-]\s*v?([\w.]+)\s*$")
    eff_raw = grab(r"^\s*(?:effective(?:\s*date)?|valid\s*from|last\s*updated)\s*[:\-]\s*(.+)$")
    audience = grab(r"^\s*audience\s*[:\-]\s*(\w+)")
    exp_raw = grab(r"^\s*(?:valid\s*(?:until|till|upto|up\s*to)|expires?(?:\s*on)?|expiry(?:\s*date)?)\s*[:\-]\s*(.+)$")
    rev_raw = grab(r"^\s*(?:review\s*by|next\s*review(?:\s*date)?|review\s*date)\s*[:\-]\s*(.+)$")
    title = re.sub(r"^q\s*:\s*", "", lines[0], flags=re.I)[:120] if lines else Path(filename).stem
    if audience:
        audience = {"public": "customer", "employee": "internal", "employees": "internal", "staff": "internal"}.get(audience.lower(), audience.lower())
        if audience not in AUDIENCES:
            audience = None
    return {
        "title": title,
        "family": re.sub(r"[^a-z0-9_\-]", "", pid.lower().replace(" ", "_")) if pid else _norm_family(Path(filename).stem),
        "version": version,
        "effective_date": parse_date(eff_raw) if eff_raw else None,
        "expiry_date": parse_date(exp_raw) if exp_raw else None,
        "review_by": parse_date(rev_raw) if rev_raw else None,
        "audience": audience,
    }


def scan_document(pages: list[str]) -> list[dict]:
    """Ingest-time safety / hygiene flags stored with the document and shown in Knowledge Health."""
    from .privacy import find_injection, scan_sensitive

    full = "\n".join(pages)
    flags: list[dict] = []
    inj = find_injection(full)
    if inj:
        flags.append({"code": "prompt_injection", "severity": "critical", "detail": inj[0][:160]})
    sens = scan_sensitive(full)
    if sens:
        flags.append({"code": "sensitive_identifiers", "severity": "warning", "detail": "contains " + ", ".join(sens) + "-like values"})
    avg = len(full.strip()) / max(len(pages), 1)
    if avg < 150:
        flags.append({"code": "low_text", "severity": "warning", "detail": f"only ~{avg:.0f} characters per page (scanned or image-heavy?)"})
    return flags


def refresh_family_status() -> None:
    """Mark the newest member of each document family 'current' and older ones 'superseded'."""
    docs = [d for d in db.list_documents(ready_only=True)]
    fams: dict[str, list[dict]] = {}
    for d in docs:
        fams.setdefault(d["family"] or d["id"], []).append(d)

    def vkey(v: str | None):
        return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.\-]", v or "0"))

    for members in fams.values():
        if len(members) == 1:
            db.update_document(members[0]["id"], status="current")
            continue
        if not any(m["effective_date"] or m["version"] for m in members):
            for m in members:
                db.update_document(m["id"], status="undated")
            continue
        ordered = sorted(members, key=lambda m: (m["effective_date"] or "", vkey(m["version"]), m["uploaded_at"] or 0))
        for i, m in enumerate(ordered):
            db.update_document(m["id"], status="current" if i == len(ordered) - 1 else "superseded")


# ------------------------------------------------------------------ chunking
_BULLET = re.compile(r"^\s*([•\-\*\u2022\u25CF]|\d+[.)]|[a-z][.)])\s+")
_NUM_HEADING = re.compile(r"^\s*\d+(\.\d+)*[.)]?\s+\S")


def _is_heading(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 80 or _BULLET.match(s) and not _NUM_HEADING.match(s):
        return False
    if re.match(r"^(q|a)\s*:", s, re.I) or ":" in s and not s.endswith(":") and len(s.split(":")[1].strip()) > 0:
        return False
    words = s.split()
    if len(words) > 10 or s.endswith((".", ",", ";", "?")):
        return False
    if _NUM_HEADING.match(s):
        return True
    if s.isupper() and len(s) > 3:
        return True
    cap = [w for w in words if w[0].isalpha()]
    return bool(cap) and len(words) <= 8 and all(w[0].isupper() or w.lower() in {"and", "of", "the", "for", "to", "a", "in", "&", "or", "on"} for w in cap)


_SENT_END = (".", "?", "!", ":")


def _units(page_text: str) -> list[tuple[str, bool]]:
    """Split a page into (text, is_heading) units.

    PDF extractors usually drop blank lines between paragraphs, so paragraph starts are inferred:
    a line that begins with a capital/digit right after a line that ended a sentence starts a new unit,
    and a short sentence-case line between sentences is treated as a heading. Wrapped lines are re-joined.
    """
    lines = [l.strip() for l in page_text.splitlines()]
    units: list[tuple[str, bool]] = []
    buf: list[str] = []

    def flush():
        if buf:
            units.append((" ".join(buf).strip(), False))
            buf.clear()

    def next_line(i: int) -> str:
        for j in range(i + 1, len(lines)):
            if lines[j]:
                return lines[j]
        return ""

    prev = ""  # previous non-empty line
    for i, line in enumerate(lines):
        if not line:
            flush()
            prev = ""
            continue
        starts_new = line[0].isupper() or line[0].isdigit()
        prev_ended = (not prev) or prev.endswith(_SENT_END)
        nxt = next_line(i)
        sentence_case_heading = (
            prev_ended and starts_new and len(line.split()) <= 6 and len(line) <= 60 and not line.endswith((".", ",", ";", "?", "!", ":"))
            and bool(nxt) and (nxt[0].isupper() or nxt[0].isdigit() or bool(_BULLET.match(nxt)))
            and not _BULLET.match(line) and not re.match(r"^(q|a)\s*:", line, re.I)
        )
        if _is_heading(line) or sentence_case_heading:
            flush()
            units.append((line, True))
        elif _BULLET.match(line) or re.match(r"^q\s*:", line, re.I):
            flush()
            buf.append(line)
        elif re.match(r"^a\s*:", line, re.I) and buf and re.match(r"^q\s*:", buf[0], re.I):
            buf.append("\n" + line)  # keep Q/A pair together
        elif buf and prev.endswith(_SENT_END) and starts_new and not re.match(r"^q\s*:", buf[0], re.I):
            flush()
            buf.append(line)
        else:
            buf.append(line)
        prev = line
    flush()
    return [(t.replace(" \n", "\n"), h) for t, h in units if t]


def chunk_page(page_text: str, max_chars: int, overlap: int, min_flush: int = 250) -> list[dict]:
    expanded: list[tuple[str, bool]] = []
    for text, is_h in _units(page_text):
        if not is_h and len(text) > max_chars:
            acc = ""
            for s in split_sentences(text):
                if acc and len(acc) + len(s) + 1 > max_chars:
                    expanded.append((acc, False))
                    acc = ""
                acc = (acc + " " + s).strip()
            if acc:
                expanded.append((acc, False))
        else:
            expanded.append((text, is_h))

    chunks: list[dict] = []
    cur: list[str] = []
    cur_len = 0
    section = None
    chunk_section = None

    def flush(carry: bool):
        nonlocal cur, cur_len, chunk_section
        body = "\n".join(cur).strip()
        if body:
            chunks.append({"text": body, "section": chunk_section})
        tail = []
        if carry and cur and len(cur[-1]) <= overlap and not _is_heading(cur[-1]):
            tail = [cur[-1]]
        cur = list(tail)
        cur_len = sum(len(x) for x in cur)
        chunk_section = section

    for text, is_h in expanded:
        if is_h:
            if cur_len >= min_flush:
                flush(carry=False)
            section = text
            if not cur:
                chunk_section = section
        elif cur and re.match(r"^q\s*:", text, re.I):
            flush(carry=False)  # FAQ rows: one Q/A pair per chunk
        elif cur and cur_len + len(text) > max_chars:
            flush(carry=True)
        if not cur and chunk_section is None:
            chunk_section = section
        cur.append(text)
        cur_len += len(text) + 1
    flush(carry=False)
    return chunks


# ------------------------------------------------------------------ pipeline
def _safe_name(name: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", name)


def ingest_file(
    path: str | Path,
    filename: str | None = None,
    audience: str = "customer",
    replace_doc_id: str | None = None,
    progress: Callable[[str], None] | None = None,
    kind: str = "file",
    hold_for_approval: bool = False,
    submitted_by: str | None = None,
) -> str:
    """Index one file. Returns the new document id. Raises IngestError / DuplicateDocument.

    With `hold_for_approval` the document is indexed but stays invisible (and replaces nothing) until approvals.approve()."""
    s = settings()
    path = Path(path)
    filename = filename or path.name
    say = progress or (lambda m: None)
    if path.suffix.lower() not in SUPPORTED:
        raise IngestError(f"Unsupported file type '{path.suffix}'. Supported: {', '.join(sorted(SUPPORTED))}")
    if path.stat().st_size > s.max_upload_mb * 1024 * 1024:
        raise IngestError(f"File is larger than {s.max_upload_mb} MB.")
    db.init_db()
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    for d in db.list_documents():
        if d["sha256"] == sha and d["id"] != replace_doc_id and d["processing_status"] in ("ready", "pending_approval"):
            raise DuplicateDocument(d["id"], d["filename"])

    doc_id = db.new_id("d")
    dest = s.uploads_dir / f"{doc_id}_{_safe_name(filename)}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, dest)
    with db.connect() as c:
        c.execute(
            "INSERT INTO documents(id,filename,audience,file_path,sha256,processing_status,uploaded_at,replaced_from,kind,submitted_by) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (doc_id, filename, audience, str(dest), sha, "extracting", time.time(), replace_doc_id, kind, submitted_by),
        )
    try:
        say("Extracting text…")
        pages = extract_pages(dest)
        meta = detect_metadata(filename, pages)
        old = db.get_document(replace_doc_id) if replace_doc_id else None
        family = meta["family"]
        if old and old.get("family") and not re.search(r"policy\s*id|document\s*id", "\n".join(pages[:2]), re.I):
            family = old["family"]  # replacing keeps the lineage unless the file declares its own ID
        doc_audience = meta["audience"] or audience
        db.update_document(
            doc_id, title=meta["title"], family=family, version=meta["version"], effective_date=meta["effective_date"],
            expiry_date=meta["expiry_date"], review_by=meta["review_by"], audience=doc_audience, pages=len(pages), processing_status="embedding",
            flags=json.dumps(scan_document(pages)),
        )
        say("Chunking…")
        rows = []
        for pno, text in enumerate(pages, start=1):
            for ch in chunk_page(text, s.chunk_chars, s.chunk_overlap):
                rows.append((pno, ch["section"], ch["text"]))
        if not rows:
            raise IngestError("No text chunks could be produced from this file.")
        say(f"Embedding {len(rows)} passages…")
        emb = get_embedder()
        texts = [f"{meta['title']} — {sec or ''}\n{txt}" for _, sec, txt in rows]
        vecs = np.vstack([emb.encode(texts[i : i + 64]) for i in range(0, len(texts), 64)]).astype(np.float32)
        with db.connect() as c:
            c.executemany(
                "INSERT INTO chunks(id,doc_id,idx,page,section,text,embedding) VALUES(?,?,?,?,?,?,?)",
                [(db.new_id("c"), doc_id, i, p, sec, txt, vecs[i].tobytes()) for i, (p, sec, txt) in enumerate(rows)],
            )
            c.execute("UPDATE documents SET chunks=?, processing_status=?, error=NULL WHERE id=?", (len(rows), "pending_approval" if hold_for_approval else "ready", doc_id))
        db.set_meta("embedder", emb.name)
    except Exception as e:
        (log.warning if isinstance(e, IngestError) else log.exception)("ingest failed for %s: %s", filename, e)
        db.update_document(doc_id, processing_status="failed", error=str(e)[:500])
        db.bump_kb_version()
        if isinstance(e, IngestError):
            raise
        raise IngestError(f"Could not process '{filename}': {e}") from e

    if hold_for_approval:
        return doc_id                       # nothing changes for readers until it is approved
    if replace_doc_id:
        delete_document(replace_doc_id, _refresh=False)
    refresh_family_status()
    db.bump_kb_version()
    try:  # suggestions are a nicety, never fatal
        from .suggestions import generate_for_document

        generate_for_document(doc_id)
    except Exception:  # pragma: no cover
        log.exception("suggestion generation failed")
    return doc_id


def faq_text(question: str, answer: str, author: str, doc_key: str, audience: str) -> str:
    from datetime import date

    return (
        f"Q: {question.strip()}\nA: {answer.strip()}\n\n"
        f"Policy ID: FAQ-{doc_key}\nEffective date: {date.today().isoformat()}\n"
        f"Approved by: {author.strip() or 'Owner'}\nAudience: {audience}\n"
    )


def ingest_faq(question: str, answer: str, author: str = "Owner", audience: str = "customer", replace_doc_id: str | None = None,
               progress: Callable[[str], None] | None = None, hold_for_approval: bool = False, submitted_by: str | None = None) -> str:
    """Index an owner-written answer as its own citable document (kind='faq')."""
    import tempfile

    question, answer = question.strip(), answer.strip()
    if len(question) < 5 or len(answer) < 5:
        raise IngestError("Please provide both a question and an answer.")
    key = db.new_id("")[:6]
    old = db.get_document(replace_doc_id) if replace_doc_id else None
    if old and (old.get("family") or "").startswith("faq-"):
        key = old["family"][4:]  # editing keeps the same lineage
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / f"faq-{key}.md"
        f.write_text(faq_text(question, answer, author, key, audience), encoding="utf-8")
        return ingest_file(f, filename=f"faq-{key}.md", audience=audience, replace_doc_id=replace_doc_id, progress=progress, kind="faq",
                           hold_for_approval=hold_for_approval, submitted_by=submitted_by)


def delete_document(doc_id: str, _refresh: bool = True) -> bool:
    """Remove a document, its file, its chunks/embeddings and suggestions."""
    d = db.get_document(doc_id)
    if not d:
        return False
    with db.connect() as c:
        c.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
        c.execute("DELETE FROM suggestions WHERE doc_id=?", (doc_id,))
        c.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    if d.get("file_path"):
        Path(d["file_path"]).unlink(missing_ok=True)
    if _refresh:
        refresh_family_status()
    db.bump_kb_version()
    return True


def reindex_all(progress: Callable[[str], None] | None = None) -> int:
    """Re-embed every stored chunk with the active embedder (e.g. after switching models)."""
    emb = get_embedder()
    with db.connect() as c:
        rows = c.execute(
            "SELECT c.id, c.text, c.section, d.title FROM chunks c JOIN documents d ON d.id=c.doc_id"
        ).fetchall()
        if rows:
            texts = [f"{r['title']} — {r['section'] or ''}\n{r['text']}" for r in rows]
            vecs = np.vstack([emb.encode(texts[i : i + 64]) for i in range(0, len(texts), 64)]).astype(np.float32)
            c.executemany("UPDATE chunks SET embedding=? WHERE id=?", [(vecs[i].tobytes(), r["id"]) for i, r in enumerate(rows)])
    db.set_meta("embedder", emb.name)
    db.bump_kb_version()
    return len(rows)
