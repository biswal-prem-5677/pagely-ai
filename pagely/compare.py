"""Document comparison: 'what changed between the previous and current policy?'"""
from __future__ import annotations

import difflib
import re

from . import db
from .llm import get_llm
from .text_utils import norm_ws, numbers_in, split_sentences

MAX_CHARS = 14000


def doc_text(doc_id: str) -> str:
    with db.connect() as c:
        rows = c.execute("SELECT page, text FROM chunks WHERE doc_id=? ORDER BY idx", (doc_id,)).fetchall()
    out, last = [], None
    for r in rows:
        if r["page"] != last:
            out.append(f"[page {r['page']}]")
            last = r["page"]
        out.append(r["text"])
    return "\n".join(out)


def version_groups() -> list[list[dict]]:
    fams: dict[str, list[dict]] = {}
    for d in db.list_documents(ready_only=True):
        fams.setdefault(d["family"] or d["id"], []).append(d)
    groups = []
    for members in fams.values():
        if len(members) > 1:
            groups.append(sorted(members, key=lambda m: (m["effective_date"] or "", m["version"] or "", m["uploaded_at"] or 0)))
    return groups


def _page_of(doc_id: str, quote: str) -> int | None:
    nq = norm_ws(quote)
    with db.connect() as c:
        for r in c.execute("SELECT page, text FROM chunks WHERE doc_id=? ORDER BY idx", (doc_id,)).fetchall():
            if nq and nq in norm_ws(r["text"]):
                return r["page"]
    return None


_HEADER = re.compile(r"^\s*(policy id|document id|version|effective date|audience|approved by|valid until|expires|review by|next review)\b", re.I)
_REPLACES = re.compile(r"\b(replaces|supersedes)\b.*\bversion\b", re.I)


def _offline_changes(old_txt: str, new_txt: str) -> list[dict]:
    """Sentence-level diff without an LLM: unchanged sentences are dropped, the rest are paired one-to-one by similarity."""
    clean = lambda t: [s for s in split_sentences(re.sub(r"\[page \d+\]", "", t)) if len(s) > 25 and not _HEADER.match(s) and not _REPLACES.search(s)]
    a, b = clean(old_txt), clean(new_txt)
    in_new, in_old = {norm_ws(x) for x in b}, {norm_ws(x) for x in a}
    a = [x for x in a if norm_ws(x) not in in_new]
    b = [x for x in b if norm_ws(x) not in in_old]
    pairs = sorted(
        ((difflib.SequenceMatcher(None, norm_ws(x), norm_ws(y)).ratio(), i, j) for i, x in enumerate(a) for j, y in enumerate(b)),
        reverse=True,
    )
    used_a: set[int] = set()
    used_b: set[int] = set()
    changes = []
    for ratio, i, j in pairs:
        if ratio < 0.5:
            break
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        changes.append((j, {"item": "Modified rule", "old": a[i], "new": b[j], "change_type": "modified", "old_quote": a[i], "new_quote": b[j]}))
    for j, y in enumerate(b):
        if j not in used_b:
            changes.append((j, {"item": "New rule", "old": "-", "new": y, "change_type": "added", "old_quote": None, "new_quote": y}))
    for i, x in enumerate(a):
        if i not in used_a:
            changes.append((len(b) + i, {"item": "Removed rule", "old": x, "new": "-", "change_type": "removed", "old_quote": x, "new_quote": None}))
    return [c for _, c in sorted(changes, key=lambda t: t[0])]


def compare_documents(doc_a_id: str, doc_b_id: str) -> dict:
    a, b = db.get_document(doc_a_id), db.get_document(doc_b_id)
    if not a or not b:
        raise ValueError("Document not found")
    old, new = sorted([a, b], key=lambda d: (d["effective_date"] or "", d["version"] or "", d["uploaded_at"] or 0))
    old_txt, new_txt = doc_text(old["id"]), doc_text(new["id"])
    llm = get_llm()
    changes, summary, engine = [], "", "offline"
    if llm.available:
        try:
            r = llm.generate_json(
                "You compare two versions of a business document. Report ONLY differences that are explicitly present in the texts. "
                "Never infer. 'old_quote' and 'new_quote' must be verbatim excerpts from the respective text (or null if the rule does not exist in that version). "
                'Return ONLY JSON: {"summary": "2-3 sentences", "changes": [{"item": "short topic", "old": "old rule", "new": "new rule", '
                '"change_type": "modified|added|removed", "old_quote": "...", "new_quote": "..."}]}',
                f"OLD VERSION ({old['filename']}, effective {old['effective_date'] or 'unknown'}):\n{old_txt[:MAX_CHARS]}\n\n"
                f"NEW VERSION ({new['filename']}, effective {new['effective_date'] or 'unknown'}):\n{new_txt[:MAX_CHARS]}",
            )
            changes, summary, engine = r.get("changes", []), r.get("summary", ""), llm.name
        except Exception:
            changes = []
    if not changes:
        changes = _offline_changes(old_txt, new_txt)
        summary = summary or f"{len(changes)} difference(s) found by text comparison (no LLM summary available)."
    for ch in changes:  # verify quotes and attach page references
        for side, d, txt in (("old", old, old_txt), ("new", new, new_txt)):
            q = ch.get(f"{side}_quote")
            if q and norm_ws(q) in norm_ws(txt):
                ch[f"{side}_page"] = _page_of(d["id"], q)
            else:
                ch[f"{side}_quote"], ch[f"{side}_page"] = None, None
        ch["numbers_changed"] = sorted(numbers_in(str(ch.get("old", ""))) ^ numbers_in(str(ch.get("new", ""))))
    changes.sort(key=lambda c: 0 if c["numbers_changed"] else 1)  # changes that involve figures first (stable otherwise)
    return {"old": old, "new": new, "summary": summary, "changes": changes, "engine": engine}
