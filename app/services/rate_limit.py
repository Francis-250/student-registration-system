import threading
import time
from collections import defaultdict, deque

from app.core.errors import AppError


class RateLimiter:
    """In-process sliding-window rate limiter.

    Protects login, registration and password setup endpoints. Each uvicorn
    worker keeps its own counters, which is sufficient for a single-instance
    deployment.
    """

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    @staticmethod
    def _prune(events: deque[float], window_seconds: int, now: float) -> None:
        cutoff = now - window_seconds
        while events and events[0] <= cutoff:
            events.popleft()

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        with self._lock:
            events = self._events.get(key)
            if not events:
                return
            self._prune(events, window_seconds, now)
            if not events:
                self._events.pop(key, None)
                return
            if len(events) >= limit:
                retry_after = max(1, int(window_seconds - (now - events[0])) + 1)
                raise AppError(
                    429,
                    "rate_limit_exceeded",
                    "Too many requests. Please try again later.",
                    details={"retry_after": retry_after},
                    headers={"Retry-After": str(retry_after)},
                )

    def record(self, key: str, window_seconds: int) -> None:
        now = time.monotonic()
        with self._lock:
            events = self._events[key]
            self._prune(events, window_seconds, now)
            events.append(now)

    def hit(self, key: str, limit: int, window_seconds: int) -> None:
        self.check(key, limit, window_seconds)
        self.record(key, window_seconds)

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)


rate_limiter = RateLimiter()
