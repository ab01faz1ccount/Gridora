"""A small per-address limit for the routes that need no sign-in (read-only share links).

It lives in this process (a restart or a second process starts counting again), which is enough to
stop one address from loading workbooks over and over; the link secret is what protects the data.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque

from .errors import DomainError


class PublicLimiter:
    def __init__(self, per_minute: int = 120, max_keys: int = 10_000) -> None:
        self.per_minute = per_minute
        self.max_keys = max_keys
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str | None) -> None:
        now = time.monotonic()
        k = key or "unknown"
        if len(self._hits) > self.max_keys:  # forget quiet addresses rather than grow without end
            for old in [x for x, q in self._hits.items() if not q or now - q[-1] > 60]:
                self._hits.pop(old, None)
        q = self._hits[k]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_minute:
            raise DomainError("rate_limited", "Too many requests. Try again in a minute.")
        q.append(now)
