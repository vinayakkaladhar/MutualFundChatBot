"""Keeps calls to Groq within the account's limits, so that none are sent only to be rejected."""

import threading
import time
from collections import deque

MINUTE = 60
DAY = 24 * 60 * 60


class GroqBudget:
    """Counts the tokens of the last minute and the requests of the last 24 hours.

    The counts are kept in memory, so they start again with the app. Groq's own limit still
    applies then, and a request it rejects gets the same fallback reply.
    """

    def __init__(self, tokens_per_minute: int, requests_per_day: int, clock=time.monotonic) -> None:
        self._tokens_per_minute = tokens_per_minute
        self._requests_per_day = requests_per_day
        self._clock = clock
        self._lock = threading.Lock()
        self._calls: deque[list[float]] = deque()  # [time, tokens], oldest first

    def reserve(self, tokens: int) -> list[float] | str:
        """Set aside tokens for one call, or name the limit that it would break."""
        with self._lock:
            now = self._clock()
            while self._calls and self._calls[0][0] <= now - DAY:
                self._calls.popleft()
            if len(self._calls) >= self._requests_per_day:
                return "requests_per_day"
            recent = sum(used for when, used in self._calls if when > now - MINUTE)
            if recent + tokens > self._tokens_per_minute:
                return "tokens_per_minute"
            call = [now, tokens]
            self._calls.append(call)
            return call

    def settle(self, call: list[float], tokens: int) -> None:
        """Replace the estimate with what the call really used."""
        with self._lock:
            call[1] = tokens
