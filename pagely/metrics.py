"""Prometheus text-format metrics: request counters/latency since process start, plus gauges read from the database.
Served at GET /metrics only when METRICS_TOKEN is set (send it as `Authorization: Bearer …`). No question text, keys or names."""
from __future__ import annotations

import threading

from . import db

BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
_lock = threading.Lock()
_requests: dict[tuple[str, int], int] = {}
_buckets = [0] * (len(BUCKETS) + 1)
_seconds = 0.0


def observe(method: str, status: int, seconds: float) -> None:
    global _seconds
    method = method if method in ("GET", "POST", "OPTIONS") else "OTHER"
    with _lock:
        _requests[(method, status)] = _requests.get((method, status), 0) + 1
        for i, b in enumerate(BUCKETS):
            if seconds <= b:
                _buckets[i] += 1
                break
        else:
            _buckets[-1] += 1
        _seconds += seconds


def reset() -> None:
    global _seconds
    with _lock:
        _requests.clear()
        _buckets[:] = [0] * len(_buckets)
        _seconds = 0.0


def _gauge(lines: list[str], name: str, help_: str, rows: list[tuple[str, float]]) -> None:
    lines += [f"# HELP {name} {help_}", f"# TYPE {name} gauge"] + [f"{name}{label} {value}" for label, value in rows]


def render() -> str:
    lines: list[str] = []
    _gauge(lines, "pagely_up", "1 if the process is serving.", [("", 1)])
    with db.connect() as c:
        def grouped(table: str) -> list[tuple[str, int]]:
            return [(f'{{status="{r["s"]}"}}', r["n"]) for r in c.execute(f"SELECT COALESCE(status,'unknown') AS s, COUNT(*) AS n FROM {table} GROUP BY 1 ORDER BY 1")]

        _gauge(lines, "pagely_questions_stored", "Questions currently in the log (retention may delete old ones), by outcome.", grouped("queries"))
        _gauge(lines, "pagely_tickets", "Escalation tickets by status.", grouped("tickets"))
        _gauge(lines, "pagely_documents", "Indexed documents.", [("", c.execute("SELECT COUNT(*) FROM documents").fetchone()[0])])
        _gauge(lines, "pagely_receipts_stored", "Signed answer receipts.", [("", c.execute("SELECT COUNT(*) FROM receipts").fetchone()[0])])
    with _lock:
        reqs, buckets, total = dict(_requests), list(_buckets), _seconds
    lines += ["# HELP pagely_http_requests_total API requests since process start.", "# TYPE pagely_http_requests_total counter"]
    lines += [f'pagely_http_requests_total{{method="{m}",status="{s}"}} {n}' for (m, s), n in sorted(reqs.items())]
    lines += ["# HELP pagely_http_request_seconds API request duration.", "# TYPE pagely_http_request_seconds histogram"]
    running = 0
    for b, n in zip(BUCKETS, buckets):
        running += n
        lines.append(f'pagely_http_request_seconds_bucket{{le="{b}"}} {running}')
    count = running + buckets[-1]
    lines += [f'pagely_http_request_seconds_bucket{{le="+Inf"}} {count}', f"pagely_http_request_seconds_sum {total:.6f}", f"pagely_http_request_seconds_count {count}"]
    return "\n".join(lines) + "\n"
