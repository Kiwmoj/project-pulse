"""A small in-process rate limiter.

Honest about what it is: counters in this process's memory. It stops a script
hammering the registration endpoint from one machine, and it is enough for the
single small server PULSE needs. It is **not** enough if the server is ever run
as more than one process, because each would keep its own counts - at that
point the limit belongs in the reverse proxy, and the deployment guide says so.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Limit:
    allowance: int
    per_seconds: float

    def describe(self) -> str:
        if self.per_seconds >= 3600:
            return f"{self.allowance} per hour"
        if self.per_seconds >= 60:
            return f"{self.allowance} every {int(self.per_seconds // 60)} minutes"
        return f"{self.allowance} every {int(self.per_seconds)} seconds"


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, limit: Limit, *, now: float | None = None) -> bool:
        """Record a hit. Returns False when the caller is over the limit."""
        moment = time.monotonic() if now is None else now
        cutoff = moment - limit.per_seconds
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit.allowance:
                return False
            bucket.append(moment)
            return True

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)

    def prune(self, older_than: float = 3600.0) -> int:
        """Drop buckets nothing has touched, so memory does not grow."""
        cutoff = time.monotonic() - older_than
        with self._lock:
            stale = [k for k, v in self._hits.items() if not v or v[-1] < cutoff]
            for key in stale:
                del self._hits[key]
            return len(stale)
