"""Suggest a MIN_DENSE value for your embedding model using the question banks.

    python scripts/calibrate.py                 # e-commerce bank, your configured embeddings
    python scripts/calibrate.py --pack all

Prints, for each threshold, how many answerable questions' gold passages still pass on dense similarity alone
(the conservative case: paraphrases and Hindi have no keyword overlap), how many pass the full gate, and how many
unanswerable questions are already blocked before the LLM is called. Then recommends the highest threshold that
keeps dense recall >= 98%. Put it in .env as MIN_DENSE=0.xx. Small banks are noisy – re-run as you add questions.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default="ecommerce")
    ap.add_argument("--target", type=float, default=0.98)
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()
    import os

    if a.offline:
        os.environ.update(EMBEDDING_BACKEND="hashing", LLM_PROVIDER="none")
    from pagely import calibrate, templates
    from pagely.embeddings import get_embedder
    from pagely.retrieval import CUSTOMER_AUDIENCES, EMPLOYEE_AUDIENCES
    from run_eval import new_workspace

    emb = get_embedder()
    rows = []
    for pack in (list(templates.TEMPLATES) if a.pack == "all" else [a.pack]):
        bank = json.loads(templates.get(pack).bank.read_text(encoding="utf-8"))["questions"]
        tmp = new_workspace(pack)
        rows += calibrate.collect(bank, lambda m: EMPLOYEE_AUDIENCES if m == "employee" else CUSTOMER_AUDIENCES)
        shutil.rmtree(tmp, ignore_errors=True)
    r = calibrate.recommend(rows, a.target)
    print(f"Embedding model: {emb.name}  (built-in default threshold: {emb.min_dense})")
    print(f"{r['n_answerable']} answerable / {r['n_unanswerable']} unanswerable questions\n")
    print(f"{'threshold':>9} | {'gold passes (dense only)':>24} | {'gold passes (full gate)':>23} | {'unanswerable blocked early':>26}")
    for row in r["table"][::5]:
        print(f"{row['threshold']:>9.2f} | {row['gold_recall']:>24.0%} | {row['gold_recall_full_gate']:>23.0%} | {row['blocked_unanswerable']:>26.0%}")
    if r["recommended"] is None:
        print("\nNo threshold reaches the target recall; check that the banks match the documents.")
    else:
        print(f"\nRecommended: MIN_DENSE={r['recommended']:.2f}   (highest threshold keeping >= {a.target:.0%} of answerable questions)")
