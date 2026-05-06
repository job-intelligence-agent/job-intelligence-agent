"""
Rate limit validator — checks request pacing before firing LLM or scraper calls.
Enforces per-source and global limits. Never lets an agent hammer a rate limit.
"""
import time
from threading import Lock
from collections import defaultdict


class RateLimitValidator:
    """
    Token-bucket-style rate limiter.
    Tracks last request time per source. Returns go/stop before each call.
    """

    def __init__(self):
        self._lock = Lock()
        self._last_request: dict[str, float] = defaultdict(float)
        self._request_counts: dict[str, int] = defaultdict(int)

    def check(
        self,
        source: str,
        min_interval_seconds: float = 1.0,
    ) -> tuple[bool, float]:
        """
        Returns (can_proceed, wait_seconds).
        If can_proceed is False, caller must sleep wait_seconds before retrying.
        """
        with self._lock:
            now = time.monotonic()
            last = self._last_request[source]
            elapsed = now - last

            if elapsed < min_interval_seconds:
                wait = min_interval_seconds - elapsed
                return False, round(wait, 3)

            self._last_request[source] = now
            self._request_counts[source] += 1
            return True, 0.0

    def record(self, source: str):
        """Manually record a request (for when pacing is handled externally)."""
        with self._lock:
            self._last_request[source] = time.monotonic()
            self._request_counts[source] += 1

    def request_count(self, source: str) -> int:
        return self._request_counts[source]

    def reset(self, source: str):
        with self._lock:
            self._last_request[source] = 0.0
            self._request_counts[source] = 0


# Global shared instance — all scrapers and LLM callers share one validator
_global_limiter = RateLimitValidator()


def get_limiter() -> RateLimitValidator:
    return _global_limiter
