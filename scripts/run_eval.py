"""Evaluate Pagely AI against the question banks and write a report.

    python scripts/run_eval.py                       # e-commerce pack with your configured LLM + embeddings
    python scripts/run_eval.py --pack all            # every industry pack
    python scripts/run_eval.py --pack hr --no-judge  # skip the LLM faithfulness judge (saves API calls)
    python scripts/run_eval.py --offline             # hashing embeddings + extractive answers (no keys; weakest mode)
    python scripts/run_eval.py --pack all --check-bank   # verify the banks themselves (gold evidence exists, as-of dates parse)

Outputs eval/results/report.md and results.json. Numbers are whatever this run measured – nothing is hard-coded.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import sys
import tempfile
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def norm(t: str) -> str:
    from pagely.text_utils import norm_ws

    return norm_ws(t)


def contains_ok(text: str, groups: list[list[str]]) -> bool:
    t = norm(text)
    return all(any(norm(alt) in t for alt in g) for g in groups)


def pct(n: int, d: int) -> str:
    return f"{100 * n / d:.0f}% ({n}/{d})" if d else "n/a"


def mean(xs: list[float]) -> str:
    return f"{statistics.mean(xs):.2f}" if xs else "n/a"


def new_workspace(pack: str) -> str:
    """Fresh database for one pack; returns the temp directory."""
    from pagely import config, db, embeddings, retrieval, templates

    tmp = tempfile.mkdtemp(prefix=f"pgl_eval_{pack}_")
    os.environ["PAGELY_DATA_DIR"] = tmp
    config.invalidate_settings_cache()
    retrieval.invalidate_cache()
    db.init_db()
    templates.load_template(pack)
    return tmp


def check_bank(pack: str, bank: list[dict]) -> int:
    from pagely import db
    from pagely.rag import extract_as_of

    with db.connect() as c:
        rows = c.execute("SELECT d.filename, c.text FROM chunks c JOIN documents d ON d.id=c.doc_id").fetchall()
    by_doc: dict[str, str] = defaultdict(str)
    for r in rows:
        by_doc[r["filename"]] += " " + norm(r["text"])
    allt = " ".join(by_doc.values())
    bad = 0
    for q in bank:
        for d in q["expected_docs"]:
            if d not in by_doc:
                print(f"[{pack}/{q['id']}] expected doc missing from index: {d}")
                bad += 1
        for ev in q["evidence_any"]:
            if norm(ev) not in allt:
                print(f"[{pack}/{q['id']}] evidence phrase not found in any chunk: {ev!r}")
                bad += 1
        if q.get("expect_as_of") and extract_as_of(q["question"]) != q["expect_as_of"]:
            print(f"[{pack}/{q['id']}] expect_as_of {q['expect_as_of']} but the question parses to {extract_as_of(q['question'])}")
            bad += 1
    print(f"bank check [{pack}]:", "OK" if not bad else f"{bad} problem(s)")
    return bad


def run_pack(pack: str, bank: list[dict], assistant, emb, llm, judge: bool) -> dict:
    from pagely import receipts
    from pagely.config import settings
    from pagely.trust import llm_entailment_check

    results = []
    for q in bank:
        t0 = time.time()
        ans = assistant.ask(q["question"], history=q.get("history", []), mode=q["mode"], session_id="eval")
        wall = (time.time() - t0) * 1000
        hits = ans.sources
        hit_docs = {h.filename for h in hits}
        exp = set(q["expected_docs"])
        ev = [norm(e) for e in q["evidence_any"]]
        r = {
            "id": q["id"], "category": q["category"], "question": q["question"], "answerable": q["answerable"], "expected_docs": q["expected_docs"],
            "status": ans.status, "conflict_flag": ans.status == "conflict", "latency_ms": wall, "answer": ans.text, "as_of": ans.as_of,
            "cited": [f"{c.filename} p.{c.page}" for c in ans.citations], "retrieved": sorted(hit_docs), "warnings": ans.warnings,
            "trust_level": ans.trust_level, "receipt_id": ans.receipt_id,
        }
        if q["answerable"] is True:
            r["doc_recall"] = len(exp & hit_docs) / len(exp) if exp else None
            r["precision"] = (sum(1 for h in hits if h.filename in exp or any(e in norm(h.text) for e in ev)) / len(hits)) if hits else 0.0
            r["evidence_hit"] = any(e in norm(h.text) for h in hits for e in ev) if ev else None
            r["refused"] = ans.status in ("refused", "guarded")
            r["content_ok"] = (not r["refused"]) and contains_ok(ans.text, q["answer_contains"])
            r["cited_expected"] = bool(exp & {c.filename for c in ans.citations}) if exp and ans.citations else False
            r["conflict_expected"] = q["expect_conflict"]
        elif q["answerable"] is False:
            r["abstained"] = ans.status in ("refused", "guarded")
        v = ans.verification or {}
        r["cite_total"], r["cite_exact"] = v.get("cited", 0), v.get("verified_exact", 0)
        if q.get("expect_as_of"):
            r["as_of_ok"] = ans.as_of == q["expect_as_of"]
        if judge and ans.status in ("answered", "partial", "conflict"):
            ok, _ = llm_entailment_check(llm, ans.text, hits)
            r["faithful"] = ok
        if ans.receipt_id:
            doc = receipts.export(ans.receipt_id)
            r["receipt_valid"] = receipts.verify_receipt(doc).verdict == "valid"
        results.append(r)
        mark = {"answered": "A", "partial": "P", "conflict": "C", "refused": "R", "smalltalk": "S", "clarify": "?", "guarded": "G"}[ans.status]
        print(f"  [{q['id']}] {mark} {ans.trust_level[:4]:>4} {wall:6.0f} ms  {q['question'][:68]}")

    ans_true = [r for r in results if r["answerable"] is True]
    ans_false = [r for r in results if r["answerable"] is False]
    k = settings().top_k
    with_exp = [r for r in ans_true if r.get("doc_recall") is not None]
    with_ev = [r for r in ans_true if r.get("evidence_hit") is not None]
    conflicts = [r for r in ans_true if r["conflict_expected"]]
    non_conf = [r for r in ans_true if not r["conflict_expected"]]
    answered = [r for r in results if r["status"] in ("answered", "partial", "conflict")]
    judged = [r for r in results if r.get("faithful") is not None]
    asof = [r for r in results if "as_of_ok" in r]
    cited_total = sum(r["cite_total"] for r in results)
    cited_exact = sum(r["cite_exact"] for r in results)
    rec = [r for r in results if "receipt_valid" in r]
    chain_ok, n_rec, chain_msg = receipts.verify_chain()
    lats = sorted(r["latency_ms"] for r in results)
    p95 = lats[min(len(lats) - 1, int(0.95 * len(lats)))] if lats else 0
    metrics = {
        f"Retrieval Recall@{k} (expected documents retrieved)": mean([r["doc_recall"] for r in with_exp]),
        f"Precision@{k} (retrieved chunks that are relevant)": mean([r["precision"] for r in with_exp]),
        f"Evidence hit@{k} (gold passage retrieved)": pct(sum(r["evidence_hit"] for r in with_ev), len(with_ev)),
        "Answer correctness (required facts present)": pct(sum(r["content_ok"] for r in ans_true), len(ans_true)),
        "False-refusal rate (answerable but refused)": pct(sum(r["refused"] for r in ans_true), len(ans_true)),
        "Abstention accuracy (unanswerable -> refused)": pct(sum(r["abstained"] for r in ans_false), len(ans_false)),
        "Conflict detection (contradictory -> flagged)": pct(sum(r["conflict_flag"] for r in conflicts), len(conflicts)),
        "Spurious conflicts (non-conflict questions flagged)": pct(sum(r["conflict_flag"] for r in non_conf), len(non_conf)),
        "As-of-date detection (date in question found)": pct(sum(r["as_of_ok"] for r in asof), len(asof)),
        "Citation correctness (quotes verbatim in source)": pct(cited_exact, cited_total),
        "Cited the expected document": pct(sum(r["cited_expected"] for r in ans_true if r["expected_docs"] and not r["refused"]), sum(1 for r in ans_true if r["expected_docs"] and not r["refused"])),
        "Answers rated 'verified' by the evidence checks": pct(sum(1 for r in answered if r["trust_level"] == "verified"), len(answered)),
        "Receipts that re-verify (integrity+signature+chain+evidence)": pct(sum(r["receipt_valid"] for r in rec), len(rec)),
        "Audit-log chain": chain_msg,
        "Faithfulness (LLM judge)": pct(sum(r["faithful"] for r in judged), len(judged)) if judged else "n/a (needs an LLM key; run without --no-judge)",
        "Answers that fell back to extraction (model call failed)": str(sum(any("LLM unavailable" in w for w in r["warnings"]) for r in results)),
        "Latency p50 / p95 (ms)": f"{statistics.median(lats):.0f} / {p95:.0f}" if lats else "n/a",
    }
    per_cat: dict[str, dict] = defaultdict(lambda: {"n": 0, "pass": 0, "info": False})
    for r in results:
        ok = r["content_ok"] if r["answerable"] is True else r["abstained"] if r["answerable"] is False else None
        c = per_cat[r["category"]]
        c["n"] += 1
        if ok is None:
            c["info"] = True
        else:
            c["pass"] += int(ok)
    return {"pack": pack, "metrics": metrics, "results": results, "per_cat": dict(per_cat)}


def failures(results: list[dict]) -> list[str]:
    out = []
    for r in results:
        problem = None
        if r["answerable"] is True and not r["content_ok"]:
            problem = f"expected facts missing (status={r['status']})"
        elif r["answerable"] is False and not r["abstained"]:
            problem = "should have abstained"
        elif r["answerable"] is True and r["conflict_expected"] and not r["conflict_flag"]:
            problem = "conflict not flagged"
        elif r["answerable"] is True and not r["conflict_expected"] and r["conflict_flag"]:
            problem = "spurious conflict"
        elif r.get("as_of_ok") is False:
            problem = "as-of date not detected"
        if problem:
            out.append(f"- **{r['id']}** – {r['question']}  \n  {problem}; cited: {', '.join(r['cited']) or '-'}  \n  answer: {r['answer'][:240].replace(chr(10), ' ')}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default="ecommerce", help="ecommerce | hr | university | hotel | saas | clinic | all")
    ap.add_argument("--out", default=str(ROOT / "eval" / "results"))
    ap.add_argument("--k", type=int, default=None, help="override TOP_K")
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--check-bank", action="store_true")
    a = ap.parse_args()

    if a.k:
        os.environ["TOP_K"] = str(a.k)
    if a.offline:
        os.environ.update(EMBEDDING_BACKEND="hashing", LLM_PROVIDER="none")
    from pagely import templates
    from pagely.embeddings import get_embedder
    from pagely.llm import get_llm
    from pagely.rag import Assistant

    packs = list(templates.TEMPLATES) if a.pack == "all" else [a.pack]
    tmps, runs, bad = [], [], 0
    emb, llm = get_embedder(), get_llm()
    if not a.check_bank:
        print(f"Embeddings: {emb.name} | LLM: {llm.name if llm.available else 'none (offline extractive)'}")
    for pack in packs:
        t = templates.get(pack)
        bank = json.loads(t.bank.read_text(encoding="utf-8"))["questions"]
        tmps.append(new_workspace(pack))
        if a.check_bank:
            bad += check_bank(pack, bank)
            continue
        print(f"\n== {t.title} ({pack}): {len(bank)} questions ==")
        runs.append(run_pack(pack, bank, Assistant(llm), emb, llm, judge=not a.no_judge and llm.available))
    for d in tmps:
        shutil.rmtree(d, ignore_errors=True)
    if a.check_bank:
        sys.exit(1 if bad else 0)

    from pagely.config import settings

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cfg = {"date": datetime.now().isoformat(timespec="seconds"), "embeddings": emb.name, "llm": llm.name if llm.available else "none (offline extractive)",
           "k": settings().top_k, "packs": packs}
    (out / "results.json").write_text(json.dumps({"config": cfg, "runs": runs}, indent=1, ensure_ascii=False), encoding="utf-8")
    md = ["# Pagely AI evaluation report", "", f"Run: {cfg['date']}  |  Embeddings: `{cfg['embeddings']}`  |  LLM: `{cfg['llm']}`  |  K={cfg['k']}  |  packs: {', '.join(packs)}", "",
          "These numbers are the measured output of this run on synthetic documents; they are not a general accuracy claim.", ""]
    for run in runs:
        md += [f"## {templates.get(run['pack']).title} (`{run['pack']}`, {len(run['results'])} questions)", "", "| Metric | Result |", "|---|---|"]
        md += [f"| {m} | {v} |" for m, v in run["metrics"].items()]
        md += ["", "| Category | Questions | Passed |", "|---|---|---|"]
        for cat, c in run["per_cat"].items():
            md.append(f"| {cat} | {c['n']} | {'informational' if c['info'] and not c['pass'] else pct(c['pass'], c['n'])} |")
        fails = failures(run["results"])
        md += ["", "**Failures and notable cases**", ""] + (fails or ["- none"]) + [""]
    (out / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    for run in runs:
        print(f"\n--- {run['pack']} ---")
        print("\n".join(f"{m}: {v}" for m, v in run["metrics"].items()))
    print(f"\nReport written to {out / 'report.md'}")


if __name__ == "__main__":
    main()
