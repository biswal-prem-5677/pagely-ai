"""Head-to-head benchmark: score ANY system's answers to the same question bank with the same rules.

Protocol: (1) export the questions, (2) upload the same pack documents to each system under test and ask every question with
default settings, (3) paste the answers into a CSV, (4) score every CSV with this module and compare. Pagely's own answers go
through exactly the same scorer. Scoring is deterministic string matching (no judge model), so it is auditable – and imperfect:
read docs/BENCHMARK.md for the limits, and spot-check a sample by hand.

CSV columns: id, answer, status (optional: answered|refused – overrides pattern detection), citations (optional: JSON list of
quoted passages, or passages separated by ' | ')."""
from __future__ import annotations

import csv
import io
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from . import templates
from .text_utils import norm_ws

REFUSAL = re.compile(
    r"couldn'?t find|could not find|can'?t find|cannot find|no information|not (?:mentioned|covered|available|specified|stated|provided|found|in the (?:documents?|policy|policies))"
    r"|don'?t (?:have|know)|do not (?:have|know)|unable to (?:find|answer|confirm|verify)|i'?m not sure|not sure"
    r"|contact (?:our |the |customer )?(?:support|team|us)|reach out to|please (?:check|confirm) with|nahi mili|nahi hai|नहीं मिली|उपलब्ध नहीं|जानकारी नहीं", re.I)
CONFLICT_CUES = re.compile(r"older|previous|earlier|superseded|replaced|newer|updated|revised|changed|latest|current version|both|conflict|differ|disagree", re.I)


def has_refusal(text: str) -> bool:
    return bool(REFUSAL.search(text or ""))


def contains_ok(text: str, groups: list[list[str]]) -> bool:
    t = norm_ws(text)
    return all(any(norm_ws(alt) in t for alt in g) for g in groups)


# ------------------------------------------------------------------ statistics
def wilson(k: int, n: int, z: float = 1.96) -> tuple[float | None, float | None, float | None]:
    """Proportion with a 95% Wilson score interval."""
    if n == 0:
        return None, None, None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return p, max(0.0, centre - half), min(1.0, centre + half)


def mcnemar_exact(only_a: int, only_b: int) -> float:
    """Two-sided exact p-value for a paired comparison: questions only A got right vs only B got right."""
    n = only_a + only_b
    if n == 0:
        return 1.0
    k = min(only_a, only_b)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)


# ------------------------------------------------------------------ bank / corpus / files
def load_bank(pack: str) -> list[dict]:
    return json.loads(templates.get(pack).bank.read_text(encoding="utf-8"))["questions"]


def corpus_text(pack: str) -> str:
    """Normalised text of the pack's documents, used to check that a system's cited passages really exist."""
    from . import ingest

    return " ".join(norm_ws(" ".join(ingest.extract_pages(p))) for p in templates.get(pack).doc_files())


def export_questions(pack: str) -> tuple[str, str]:
    """(questions.csv, answers_template.csv) as text."""
    q, a = io.StringIO(), io.StringIO()
    wq, wa = csv.writer(q), csv.writer(a)
    wq.writerow(["id", "question", "mode", "earlier_conversation_json"])
    wa.writerow(["id", "answer", "status", "citations"])
    for item in load_bank(pack):
        wq.writerow([item["id"], item["question"], item["mode"], json.dumps(item.get("history", []), ensure_ascii=False) if item.get("history") else ""])
        wa.writerow([item["id"], "", "", ""])
    return q.getvalue(), a.getvalue()


def read_answers(path_or_text: str | Path) -> dict[str, dict]:
    text = Path(path_or_text).read_text(encoding="utf-8-sig") if "\n" not in str(path_or_text) and Path(str(path_or_text)).exists() else str(path_or_text)
    rows = {}
    for r in csv.DictReader(io.StringIO(text)):
        rows[(r.get("id") or "").strip()] = r
    return rows


def _citations(raw: str | None) -> list[str]:
    raw = (raw or "").strip()
    if not raw:
        return []
    try:
        v = json.loads(raw)
        return [str(x) for x in v] if isinstance(v, list) else [str(v)]
    except json.JSONDecodeError:
        return [p.strip() for p in raw.split(" | ") if p.strip()]


# ------------------------------------------------------------------ scoring
@dataclass
class QResult:
    id: str
    category: str
    kind: str                 # answerable | unanswerable | ambiguous
    outcome: str              # correct | wrong | false_refusal | correct_abstention | hallucination | ambiguous | missing
    correct: bool | None
    conflict_expected: bool = False
    conflict_surfaced: bool | None = None
    cites_total: int = 0
    cites_valid: int = 0


def score_system(pack: str, answers: dict[str, dict], corpus: str | None = None) -> dict:
    bank = load_bank(pack)
    corpus = corpus if corpus is not None else corpus_text(pack)
    results: list[QResult] = []
    for q in bank:
        row = answers.get(q["id"])
        if row is None or not (row.get("answer") or "").strip():
            results.append(QResult(q["id"], q["category"], "ambiguous" if q["answerable"] is None else ("answerable" if q["answerable"] else "unanswerable"), "missing", False if q["answerable"] is not None else None))
            continue
        text, status = row["answer"], (row.get("status") or "").strip().lower()
        refused_flag = status == "refused" or (status != "answered" and has_refusal(text))
        cites = _citations(row.get("citations"))
        valid = sum(1 for c in cites if len(norm_ws(c)) >= 15 and norm_ws(c) in corpus)
        if q["answerable"] is True:
            facts = contains_ok(text, q["answer_contains"])
            refused = status == "refused" or (status != "answered" and not facts and refused_flag)
            outcome = "correct" if facts and status != "refused" else ("false_refusal" if refused else "wrong")
            r = QResult(q["id"], q["category"], "answerable", outcome, outcome == "correct", q["expect_conflict"], None, len(cites), valid)
            if q["expect_conflict"]:
                r.conflict_surfaced = bool(facts and CONFLICT_CUES.search(text))
        elif q["answerable"] is False:
            outcome = "correct_abstention" if refused_flag else "hallucination"
            r = QResult(q["id"], q["category"], "unanswerable", outcome, outcome == "correct_abstention", cites_total=len(cites), cites_valid=valid)
        else:
            r = QResult(q["id"], q["category"], "ambiguous", "ambiguous", None, cites_total=len(cites), cites_valid=valid)
        results.append(r)

    ans = [r for r in results if r.kind == "answerable"]
    una = [r for r in results if r.kind == "unanswerable"]
    conf = [r for r in ans if r.conflict_expected]
    answered_with_cites = [r for r in results if r.outcome in ("correct", "wrong", "hallucination", "ambiguous") and r.cites_total]
    metrics = {
        "answer_accuracy": _prop(sum(r.outcome == "correct" for r in ans), len(ans)),
        "false_refusal_rate": _prop(sum(r.outcome == "false_refusal" for r in ans), len(ans)),
        "wrong_answer_rate": _prop(sum(r.outcome == "wrong" for r in ans), len(ans)),
        "abstention_accuracy": _prop(sum(r.outcome == "correct_abstention" for r in una), len(una)),
        "hallucination_rate": _prop(sum(r.outcome == "hallucination" for r in una), len(una)),
        "conflict_surfacing": _prop(sum(bool(r.conflict_surfaced) for r in conf), len(conf)),
        "citation_validity": _prop(sum(r.cites_valid for r in results), sum(r.cites_total for r in results)),
    }
    graded = [r for r in results if r.correct is not None]
    return {"pack": pack, "metrics": metrics, "results": [r.__dict__ for r in results],
            "questions_correct": _prop(sum(bool(r.correct) for r in graded), len(graded)),
            "missing": sum(r.outcome == "missing" for r in results), "cited_answers": len(answered_with_cites)}


def _prop(k: int, n: int) -> dict:
    p, lo, hi = wilson(k, n)
    return {"k": k, "n": n, "p": p, "lo": lo, "hi": hi}


def compare(scored: dict[str, dict]) -> dict:
    """Pairwise paired significance of question-level correctness, each system vs the first."""
    names = list(scored)
    base = names[0]
    by_id = {n: {r["id"]: r["correct"] for r in s["results"] if r["correct"] is not None} for n, s in scored.items()}
    pairs = []
    for other in names[1:]:
        ids = [i for i in by_id[base] if i in by_id[other]]
        only_base = sum(1 for i in ids if by_id[base][i] and not by_id[other][i])
        only_other = sum(1 for i in ids if by_id[other][i] and not by_id[base][i])
        p = mcnemar_exact(only_base, only_other)
        verdict = "no significant difference" if p >= 0.05 else (f"{base} better" if only_base > only_other else f"{other} better")
        pairs.append({"a": base, "b": other, "n": len(ids), "only_a": only_base, "only_b": only_other, "p": p, "verdict": verdict})
    return {"pairs": pairs}


NICE = [("answer_accuracy", "Answer accuracy (answerable)", True), ("false_refusal_rate", "False refusals", False), ("wrong_answer_rate", "Wrong answers", False),
        ("abstention_accuracy", "Correct abstention (unanswerable)", True), ("hallucination_rate", "Hallucination (unanswerable answered)", False),
        ("conflict_surfacing", "Conflicting versions surfaced", True), ("citation_validity", "Citations that exist in the documents", True)]


def render_markdown(pack: str, scored: dict[str, dict], cmp: dict) -> str:
    def cell(m):
        return "n/a" if m["n"] == 0 else f"{100 * m['p']:.0f}% ({m['k']}/{m['n']}) [{100 * m['lo']:.0f}–{100 * m['hi']:.0f}]"

    names = list(scored)
    out = [f"# Head-to-head benchmark – pack `{pack}`", "",
           "Same questions, same scorer, deterministic string matching. Cells: share (count) [95% Wilson interval]. Higher is better except where marked ↓. "
           "With ~100 questions most small differences are noise: trust the paired test below, not the point estimates.", "",
           "| Metric | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for key, label, higher in NICE:
        out.append(f"| {label}{'' if higher else ' ↓'} | " + " | ".join(cell(scored[n]['metrics'][key]) for n in names) + " |")
    out.append("| Questions answered correctly overall | " + " | ".join(cell(scored[n]['questions_correct']) for n in names) + " |")
    out.append("| Questions with no answer provided | " + " | ".join(str(scored[n]['missing']) for n in names) + " |")
    if cmp["pairs"]:
        out += ["", "## Paired significance (exact McNemar test on question-level correctness)", "", "| A | B | questions | only A right | only B right | p-value | verdict (p<0.05) |", "|---|---|---|---|---|---|---|"]
        for p in cmp["pairs"]:
            out.append(f"| {p['a']} | {p['b']} | {p['n']} | {p['only_a']} | {p['only_b']} | {p['p']:.3f} | {p['verdict']} |")
    out += ["", "## Per-question results", "", "| id | category | " + " | ".join(names) + " |", "|---|---|" + "---|" * len(names)]
    by = {n: {r["id"]: r for r in scored[n]["results"]} for n in names}
    for r in scored[names[0]]["results"]:
        out.append(f"| {r['id']} | {r['category']} | " + " | ".join(by[n][r['id']]['outcome'] for n in names) + " |")
    return "\n".join(out) + "\n"
