"""Gap -> answer loop: turn unanswered questions into owner-approved, citable answers.

The assistant never invents policy. When people ask something the documents don't cover, the owner writes the
answer; it is stored as its own document (kind='faq', with author and date), becomes citable like any other
source, and the matching unanswered questions are marked resolved. `verify_fix` re-asks the question so the
owner can see the new answer and its citation before moving on.
"""
from __future__ import annotations

import json

from collections import defaultdict
from typing import Callable

from . import analytics, db, ingest


def unresolved_gaps(limit: int = 20) -> list[dict]:
    """Unanswered questions grouped by normalised text, most frequent first."""
    with db.connect() as c:
        rows = c.execute("SELECT id, question, search_query, ts FROM queries WHERE status='refused' AND resolved_by IS NULL ORDER BY ts DESC").fetchall()
    groups: dict[str, dict] = defaultdict(lambda: {"count": 0, "example": "", "ids": [], "last": 0.0})
    for r in rows:
        k = analytics.question_key(r["search_query"] or r["question"])
        if not k:
            continue
        g = groups[k]
        g["count"] += 1
        g["ids"].append(r["id"])
        if r["ts"] > g["last"]:
            g["last"], g["example"] = r["ts"], r["question"]
    out = [{"key": k, **v} for k, v in groups.items()]
    out.sort(key=lambda g: (-g["count"], -g["last"]))
    return out[:limit]


def mark_resolved(query_ids: list[str], doc_id: str) -> int:
    if not query_ids:
        return 0
    with db.connect() as c:
        c.executemany("UPDATE queries SET resolved_by=? WHERE id=?", [(doc_id, q) for q in query_ids])
    return len(query_ids)


def publish_answer(question: str, answer: str, author: str = "Owner", audience: str = "customer", query_ids: list[str] | None = None,
                   progress: Callable[[str], None] | None = None, hold_for_approval: bool = False, submitted_by: str | None = None) -> dict:
    doc_id = ingest.ingest_faq(question, answer, author=author, audience=audience, progress=progress, hold_for_approval=hold_for_approval, submitted_by=submitted_by)
    if hold_for_approval:        # the gap is only closed once the answer is actually live
        db.update_document(doc_id, gap_ids=json.dumps(query_ids or []))
        return {"doc_id": doc_id, "resolved": 0, "pending": True}
    return {"doc_id": doc_id, "resolved": mark_resolved(query_ids or [], doc_id), "pending": False}


def faq_entries() -> list[dict]:
    return [d for d in db.list_documents() if d.get("kind") == "faq"]


def verify_fix(question: str, mode: str = "customer"):
    """Re-ask without logging: shows what a customer would get now, including the citation to the new entry."""
    from .rag import Assistant

    return Assistant().ask(question, mode=mode, log=False)
