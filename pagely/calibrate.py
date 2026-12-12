"""Measure the retrieval relevance gate instead of guessing it.

The gate lets a question reach the model only if some retrieved passage has dense similarity >= t (or enough
keyword coverage). Too high and answerable questions are refused; too low and nothing is blocked early.
`recommend` picks the highest t at which >= target_recall of the *answerable* questions' gold passages still pass on
dense similarity ALONE. The keyword-coverage clause is deliberately ignored for the recommendation: paraphrased and
Hindi questions have no keyword overlap, so they depend on the dense path. (The table also shows the full-gate numbers.)
Small banks give noisy answers: treat the result as a starting point and re-run after adding questions.
"""
from __future__ import annotations

from .text_utils import norm_ws

COVERAGE_PASS = 0.5


def collect(bank: list[dict], allowed_for_mode) -> list[dict]:
    """Run retrieval (no LLM) for every question and record similarity scores."""
    from .retrieval import retrieve

    rows = []
    for q in bank:
        res = retrieve([q["question"]], allowed_for_mode(q["mode"]), top_k=8)
        cands = res.candidates
        ev = [norm_ws(e) for e in q.get("evidence_any", [])]
        gold = [(h.dense, h.coverage) for h in cands if ev and any(e in norm_ws(h.text) for e in ev)]
        rows.append({"id": q["id"], "answerable": q["answerable"], "gold": gold, "cands": [(h.dense, h.coverage) for h in cands],
                     "best_dense": max((h.dense for h in cands), default=0.0), "gold_best": max((g[0] for g in gold), default=None)})
    return rows


def _passes(pairs: list[tuple[float, float]], t: float) -> bool:
    return any(d >= t or c >= COVERAGE_PASS for d, c in pairs)


def _passes_dense(pairs: list[tuple[float, float]], t: float) -> bool:
    return any(d >= t for d, _ in pairs)


def recommend(rows: list[dict], target_recall: float = 0.98) -> dict:
    answerable = [r for r in rows if r["answerable"] is True and r["gold"]]
    unanswerable = [r for r in rows if r["answerable"] is False]
    table = []
    for i in range(0, 91):
        t = i / 100
        dense_recall = sum(_passes_dense(r["gold"], t) for r in answerable) / len(answerable) if answerable else None
        gate_recall = sum(_passes(r["gold"], t) for r in answerable) / len(answerable) if answerable else None
        blocked = sum(not _passes(r["cands"], t) for r in unanswerable) / len(unanswerable) if unanswerable else None
        table.append({"threshold": t, "gold_recall": dense_recall, "gold_recall_full_gate": gate_recall, "blocked_unanswerable": blocked})
    ok = [row for row in table if row["gold_recall"] is not None and row["gold_recall"] >= target_recall]
    return {"recommended": ok[-1]["threshold"] if ok else None, "table": table, "n_answerable": len(answerable), "n_unanswerable": len(unanswerable),
            "target_recall": target_recall}
