"""Measure index build time, memory and query latency at several corpus sizes (synthetic text, random vectors).

    python scripts/bench_retrieval.py --sizes 2000 10000 50000 --dim 384

Run it on the machine you will deploy on: the numbers below the README quotes come from a different machine.
It times the retrieval core only (BM25 + dense search + fusion); the model call and embedding of the question are separate.
"""
import argparse
import random
import statistics
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pagely.retrieval import CUSTOMER_AUDIENCES, Index, _search_one  # noqa: E402


def make_rows(n: int, vocab: list[str], rng: random.Random) -> list[dict]:
    weights = [1 / (i + 1) for i in range(len(vocab))]  # Zipf-like word frequencies
    rows = []
    for i in range(n):
        doc = f"d{i // 50}"
        words = rng.choices(vocab, weights=weights, k=120)
        rows.append({"chunk_id": f"c{i}", "doc_id": doc, "page": 1 + (i % 5), "section": None, "text": " ".join(words), "title": f"Doc {doc}",
                     "filename": f"{doc}.pdf", "version": None, "effective_date": None, "doc_status": "current", "family": doc, "audience": "customer",
                     "expiry_date": None, "kind": "file"})
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", type=int, nargs="+", default=[2000, 10000, 50000])
    ap.add_argument("--dim", type=int, default=384)
    ap.add_argument("--queries", type=int, default=60)
    a = ap.parse_args()
    rng = random.Random(7)
    vocab = [f"word{i}" for i in range(6000)]
    emb = SimpleNamespace(min_dense=0.28)
    print(f"{'chunks':>8} {'index build':>12} {'vectors':>9} {'query p50':>10} {'query p95':>10}")
    for n in a.sizes:
        rows = make_rows(n, vocab, rng)
        mat = np.random.default_rng(1).standard_normal((n, a.dim)).astype(np.float32)
        mat /= np.linalg.norm(mat, axis=1, keepdims=True)
        t0 = time.time()
        index = Index(rows, mat, "bench")
        build = time.time() - t0
        lat = []
        for _ in range(a.queries):
            q = " ".join(rng.choices(vocab, weights=[1 / (i + 1) for i in range(len(vocab))], k=8))
            qv = np.random.default_rng(rng.randrange(10**6)).standard_normal(a.dim).astype(np.float32)
            qv /= np.linalg.norm(qv)
            t = time.perf_counter()
            _search_one(index, emb, q, qv, CUSTOMER_AUDIENCES, None)
            lat.append((time.perf_counter() - t) * 1000)
        lat.sort()
        print(f"{n:>8} {build:>10.1f} s {n * a.dim * 4 / 1e6:>7.0f} MB {statistics.median(lat):>8.1f} ms {lat[int(0.95 * len(lat))]:>8.1f} ms")
