"""Tiny thread-safe token-bucket rate limiter (per key: session id, API key, client IP)."""
from __future__ import annotations

import threading
import time


class RateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def allow(self, key: str, per_minute: int, now: float | None = None) -> tuple[bool, float]:
        """Returns (allowed, seconds_until_next_token). per_minute<=0 disables limiting."""
        if per_minute <= 0:
            return True, 0.0
        now = time.monotonic() if now is None else now
        rate = per_minute / 60.0
        with self._lock:
            tokens, last = self._buckets.get(key, (float(per_minute), now))
            tokens = min(float(per_minute), tokens + (now - last) * rate)
            if tokens >= 1.0:
                self._buckets[key] = (tokens - 1.0, now)
                return True, 0.0
            self._buckets[key] = (tokens, now)
            if len(self._buckets) > 10000:  # bound memory
                self._buckets = {k: v for k, v in self._buckets.items() if now - v[1] < 600}
            return False, (1.0 - tokens) / rate


limiter = RateLimiter()
