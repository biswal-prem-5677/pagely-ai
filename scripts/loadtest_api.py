"""Load-test a running Pagely API server (standard library only).

    python scripts/loadtest_api.py --url http://127.0.0.1:8787 --key pgl_… --concurrency 16 --requests 400

Reports status-code counts, latency percentiles and throughput. Raise RATE_LIMIT_PER_MIN / KEY_RATE_LIMIT_PER_MIN on the server
first (or you are measuring the limiter), and remember the LLM call dominates latency in a real deployment: run it against your
real configuration before trusting any capacity number."""
import argparse
import json
import statistics
import threading
import time
import urllib.error
import urllib.request
from collections import Counter

QUESTIONS = ["How long does standard delivery take?", "How much does express delivery cost?", "What is the return window?",
             "Which payment methods do you accept?", "Do you offer free delivery to Mars?", "What is the warranty on smartphones?"]


def one(url: str, key: str, q: str, results: list, lock: threading.Lock) -> None:
    req = urllib.request.Request(url + "/v1/ask", data=json.dumps({"question": q}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        status = e.code
    except Exception as e:  # connection reset, timeout...
        status = type(e).__name__
    with lock:
        results.append((status, (time.perf_counter() - t) * 1000))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8787")
    ap.add_argument("--key", required=True)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--requests", type=int, default=200)
    a = ap.parse_args()
    results, lock, idx = [], threading.Lock(), iter(range(a.requests))
    counter = threading.Lock()

    def worker():
        while True:
            with counter:
                i = next(idx, None)
            if i is None:
                return
            one(a.url.rstrip("/"), a.key, QUESTIONS[i % len(QUESTIONS)], results, lock)

    t0 = time.time()
    threads = [threading.Thread(target=worker) for _ in range(a.concurrency)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    wall = time.time() - t0
    lat = sorted(ms for st, ms in results if st == 200)
    print(f"{len(results)} requests, concurrency {a.concurrency}, {wall:.1f} s -> {len(results) / wall:.1f} req/s")
    print("status codes:", dict(Counter(str(s) for s, _ in results)))
    if lat:
        print(f"latency ms: p50 {statistics.median(lat):.0f} · p95 {lat[int(0.95 * len(lat))]:.0f} · p99 {lat[min(len(lat) - 1, int(0.99 * len(lat)))]:.0f} · max {lat[-1]:.0f}")
