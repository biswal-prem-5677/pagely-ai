"""Auto-generated suggested questions per document (LLM when available, heading-based otherwise)."""
from __future__ import annotations

import random
import re

from . import db
from .llm import get_llm


def _clean_heading(h: str) -> str:
    return re.sub(r"^\s*\d+(\.\d+)*[.)]?\s*", "", h).strip().rstrip(":")


def heuristic_questions(title: str, sections: list[str], n: int = 6) -> list[str]:
    qs, seen = [], set()
    for sec in sections:
        h = _clean_heading(sec or "")
        k = h.lower()
        if not h or k in seen or k == title.lower() or len(h) < 4 or ":" in h:
            continue
        seen.add(k)
        qs.append(f"What does the policy say about {k}?" if len(h.split()) <= 6 else f"Tell me about: {h}")
        if len(qs) >= n:
            break
    return qs


def generate_for_document(doc_id: str, n: int = 6) -> list[str]:
    doc = db.get_document(doc_id)
    if not doc:
        return []
    with db.connect() as c:
        rows = c.execute("SELECT section, text FROM chunks WHERE doc_id=? ORDER BY idx", (doc_id,)).fetchall()
    sample = "\n\n".join(r["text"] for r in rows)[:5000]
    qs: list[str] = []
    llm = get_llm()
    if llm.available:
        try:
            r = llm.generate_json(
                "You write FAQ-style questions that a customer or employee would ask and that the given document can answer. "
                'Return ONLY JSON: {"questions": ["..."]}. Questions must be short, natural, specific, and answerable from the text.',
                f"Write {n} questions for this document.\n\nDOCUMENT ({doc['filename']}):\n{sample}",
            )
            qs = [str(q).strip() for q in r.get("questions", []) if str(q).strip()][:n]
        except Exception:
            qs = []
    if not qs:
        sections = list(dict.fromkeys(r["section"] for r in rows if r["section"]))
        qs = heuristic_questions(doc["title"] or doc["filename"], sections, n)
    with db.connect() as c:
        c.execute("DELETE FROM suggestions WHERE doc_id=?", (doc_id,))
        c.executemany("INSERT INTO suggestions(doc_id, question) VALUES(?,?)", [(doc_id, q) for q in qs])
    return qs


def sample_suggestions(audiences: tuple[str, ...], n: int = 6, seed: int | None = None) -> list[str]:
    with db.connect() as c:
        rows = c.execute(
            """SELECT s.question FROM suggestions s JOIN documents d ON d.id=s.doc_id
               WHERE d.processing_status='ready' AND d.status!='superseded' AND d.audience IN (%s)""" % ",".join("?" * len(audiences)),
            audiences,
        ).fetchall()
    qs = list(dict.fromkeys(r["question"] for r in rows))
    random.Random(seed).shuffle(qs)
    return qs[:n]
