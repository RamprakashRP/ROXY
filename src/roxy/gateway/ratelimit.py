"""Sliding-window per-device/IP rate limiter for ROXY Gateway."""

import time
from collections import deque
from collections.abc import Callable


class SlidingWindowRateLimiter:
    """In-memory sliding-window rate limiter keyed by device ID or client IP."""

    def __init__(
        self,
        *,
        max_requests_per_minute: int = 60,
        window_seconds: float = 60.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.max_requests = max(0, max_requests_per_minute)
        self.window_seconds = max(1.0, window_seconds)
        self._clock = clock or time.monotonic
        self._buckets: dict[str, deque[float]] = {}

    def check_allowed(self, key: str) -> tuple[bool, int]:
        """Return `(allowed, retry_after_seconds)` for `key`."""
        if self.max_requests == 0:
            return True, 0

        now = self._clock()
        bucket = self._buckets.setdefault(key, deque())
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= self.max_requests:
            oldest = bucket[0]
            retry_after = max(1, int(self.window_seconds - (now - oldest)) + 1)
            return False, retry_after

        bucket.append(now)
        return True, 0
