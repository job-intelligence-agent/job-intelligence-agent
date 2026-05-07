"""
Tiny TTL cache for external-signal calls.

Why not reuse `services.cache` (LLM cache)?
  - LLM cache uses model_name + prompt_hash invalidation; doesn't fit here.
  - External signals share a simple (source, key) → (value, expires_at) shape.
  - Cache is in-process: each backend container holds its own copy. That's
    fine — external sources are advisory, not load-bearing. A second container
    paying once for its first request is acceptable.

Each source module asks for `get_or_fetch(source, key, fetcher, ttl_hours)`
and the cache handles the rest.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable

from services.logger import get_logger

logger = get_logger("external_signals.cache")

# (source, key) → (expires_at_epoch, value)
_CACHE: dict[tuple[str, str], tuple[float, Any]] = {}
# Per-key inflight locks so concurrent callers don't all fetch the same key.
_LOCKS: dict[tuple[str, str], asyncio.Lock] = {}


def _lock_for(source: str, key: str) -> asyncio.Lock:
    k = (source, key)
    if k not in _LOCKS:
        _LOCKS[k] = asyncio.Lock()
    return _LOCKS[k]


async def get_or_fetch(
    source: str,
    key: str,
    fetcher: Callable[[], Awaitable[Any]],
    ttl_hours: float = 24.0,
    fail_value: Any = None,
) -> Any:
    """
    Return cached value if fresh; otherwise call `fetcher()` once (with a
    per-key lock so concurrent callers don't dogpile), cache the result,
    and return it. On fetcher exception, log and return `fail_value`.

    `ttl_hours` is intentionally a float so callers can use sub-hour TTLs
    for fast-moving signals (e.g. 1.0 hour for HN). Default 24h is the
    sweet spot for most signal sources.
    """
    now = time.time()
    cached = _CACHE.get((source, key))
    if cached and cached[0] > now:
        return cached[1]

    lock = _lock_for(source, key)
    async with lock:
        # Re-check: another caller may have populated under the lock.
        cached = _CACHE.get((source, key))
        if cached and cached[0] > time.time():
            return cached[1]
        try:
            value = await fetcher()
        except Exception as e:
            logger.warning(
                "external_signal_fetch_failed",
                source=source, key=key, error=str(e),
            )
            return fail_value
        _CACHE[(source, key)] = (time.time() + ttl_hours * 3600, value)
        return value


def clear_cache() -> None:
    """Test/admin helper — flush all entries."""
    _CACHE.clear()
    _LOCKS.clear()
