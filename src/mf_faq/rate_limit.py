"""A per-client limit on questions, held in memory."""

import time
from collections import deque
from collections.abc import Callable
from threading import Lock

WINDOW_SECONDS = 60


class RateLimiter:
    def __init__(self, limit: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._limit = limit
        self._clock = clock
        self._requests: dict[str, deque[float]] = {}
        self._next_cleanup = 0.0
        self._lock = Lock()

    def allow(self, client: str) -> bool:
        with self._lock:
            now = self._clock()
            if now >= self._next_cleanup:
                self._forget_idle_clients(now)
            times = self._requests.setdefault(client, deque())
            while times and times[0] <= now - WINDOW_SECONDS:
                times.popleft()
            if len(times) >= self._limit:
                return False
            times.append(now)
            return True

    def _forget_idle_clients(self, now: float) -> None:
        cutoff = now - WINDOW_SECONDS
        self._requests = {c: t for c, t in self._requests.items() if t and t[-1] > cutoff}
        self._next_cleanup = now + WINDOW_SECONDS
