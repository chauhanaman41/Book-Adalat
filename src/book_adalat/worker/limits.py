from __future__ import annotations

import threading
import time
from collections import deque

from book_adalat.domain.errors import QuotaExceededError


class SlidingWindowLimiter:
    """Thread-safe in-memory sliding window rate limiter for HTTP abuse protection."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def check_and_record(
        self,
        bucket_key: str,
        *,
        limit: int,
        window_seconds: int,
        now_monotonic: float | None = None,
    ) -> None:
        now = time.monotonic() if now_monotonic is None else now_monotonic
        cutoff = now - window_seconds
        with self._lock:
            dq = self._buckets.setdefault(bucket_key, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(dq[0] + window_seconds - now) + 1)
                raise QuotaExceededError(
                    "rate_limited",
                    "Too many requests. Please slow down and try again.",
                    retry_after_seconds=retry_after,
                )
            dq.append(now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
