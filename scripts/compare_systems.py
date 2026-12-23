"""Head-to-head benchmark of Pagely AI against any other system on the same question bank.

    python scripts/compare_systems.py export --pack ecommerce --out bench/       # questions.csv + answers_template.csv
    python scripts/compare_systems.py run-pagely --pack ecommerce --out bench/pagely.csv   # Pagely's answers (your configured model)
    #   …upload the pack's documents to the other system, ask every question, fill a copy of answers_template.csv → bench/other.csv
    python scripts/compare_systems.py compare --pack ecommerce bench/pagely.csv bench/other.csv --names Pagely Other --out bench/report.md

Read docs/BENCHMARK.md first: fairness rules, what the scorer can and cannot judge, and how to read the significance test."""
import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export"); e.add_argument("--pack", default="ecommerce"); e.add_argument("--out", default="bench")
    r = sub.add_parser("run-pagely"); r.add_argument("--pack", default="ecommerce"); r.add_argument("--out", default="bench/pagely.csv"); r.add_argument("--offline", action="store_true")
    c = sub.add_parser("compare"); c.add_argument("--pack", default="ecommerce"); c.add_argument("files", nargs="+"); c.add_argument("--names", nargs="*"); c.add_argument("--out")
    a = ap.parse_args()
    from pagely import benchmark

    if a.cmd == "export":
        out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
        q, t = benchmark.export_questions(a.pack)
        (out / "questions.csv").write_text(q, encoding="utf-8"); (out / "answers_template.csv").write_text(t, encoding="utf-8")
        print(f"wrote {out/'questions.csv'} and {out/'answers_template.csv'} – {len(benchmark.load_bank(a.pack))} questions. Documents to upload: templates/ (or sample_docs/ for ecommerce).")
    elif a.cmd == "run-pagely":
        import os

        if a.offline:
            os.environ.update(EMBEDDING_BACKEND="hashing", LLM_PROVIDER="none")
        from run_eval import new_workspace
        from pagely.rag import Assistant

        tmp = new_workspace(a.pack)
        asst, rows = Assistant(), []
        for q in benchmark.load_bank(a.pack):
            ans = asst.ask(q["question"], history=q.get("history", []), mode=q["mode"], session_id="bench")
            rows.append([q["id"], ans.text, "refused" if ans.status in ("refused", "guarded") else "answered", json.dumps([c.quote for c in ans.citations], ensure_ascii=False)])
            print(f"  [{q['id']}] {ans.status}")
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        with open(a.out, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(["id", "answer", "status", "citations"]); w.writerows(rows)
        shutil.rmtree(tmp, ignore_errors=True)
        print("wrote", a.out)
    else:
        names = a.names or [Path(f).stem for f in a.files]
        if len(names) != len(a.files):
            sys.exit("--names must match the number of files")
        corpus = benchmark.corpus_text(a.pack)
        scored = {n: benchmark.score_system(a.pack, benchmark.read_answers(f), corpus) for n, f in zip(names, a.files)}
        md = benchmark.render_markdown(a.pack, scored, benchmark.compare(scored))
        if a.out:
            Path(a.out).write_text(md, encoding="utf-8"); Path(a.out).with_suffix(".json").write_text(json.dumps(scored, indent=1), encoding="utf-8")
            print("wrote", a.out)
        print(md)
