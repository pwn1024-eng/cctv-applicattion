"""In-memory sliding-window limiter (per process). Swap for Redis when scaling the API horizontally."""
from __future__ import annotations

import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    def __init__(self, max_events: int, window_seconds: float):
        self.max_events = max_events
        self.window = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str) -> deque[float]:
        q = self._events[key]
        cutoff = time.monotonic() - self.window
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def count(self, key: str) -> int:
        return len(self._prune(key))

    def record(self, key: str) -> None:
        self._prune(key).append(time.monotonic())

    def hit(self, key: str) -> bool:
        """Record an event; False if the key is over its budget."""
        q = self._prune(key)
        if len(q) >= self.max_events:
            return False
        q.append(time.monotonic())
        return True

    def reset(self, key: str | None = None) -> None:
        if key is None:
            self._events.clear()
        else:
            self._events.pop(key, None)
