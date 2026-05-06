"""
Rate limiter middleware — personal use, single-user tool.

Enforces:
  1. Scan concurrency: max 1 active scan at a time
  2. Scan cooldown: configurable minimum gap between scans (default 10 min)
  3. General request rate: token-bucket per IP (protects against runaway scripts)

Context: this is a single-user local tool, not a public API.
Rate limits are generous and exist to prevent accidental hammering, not to
throttle legitimate use.
"""
import asyncio
import time
from collections import defaultdict
from typing import Optional

from fastapi import Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from services.logger import get_logger

logger = get_logger("rate_limiter")

# Scan-level limits
MAX_CONCURRENT_SCANS = 1
SCAN_COOLDOWN_SECONDS = 600          # 10 min between scans

# Per-IP general request rate limit (token bucket)
# 120 requests per minute — effectively unlimited for human use
IP_BUCKET_CAPACITY = 120
IP_BUCKET_REFILL_RATE = 2.0          # tokens per second

# Paths that trigger scan-level enforcement
_SCAN_START_PATH = "/api/scan/start"
_SCAN_METHOD = "POST"

# Module-level state — single-process, single-user tool
_active_scans: int = 0
_last_scan_completed_at: float = 0.0
_scan_lock = asyncio.Lock()

# Per-IP token buckets: {ip: {"tokens": float, "last_refill": float}}
_ip_buckets: dict[str, dict] = defaultdict(lambda: {
    "tokens": IP_BUCKET_CAPACITY,
    "last_refill": time.monotonic(),
})
_bucket_lock = asyncio.Lock()


class RateLimiterMiddleware(BaseHTTPMiddleware):

    async def dispatch(self, request: Request, call_next) -> Response:
        client_ip = _get_client_ip(request)

        # General IP rate check (all routes)
        if not await _consume_token(client_ip):
            logger.warning(
                "rate_limit_exceeded",
                ip=client_ip,
                path=request.url.path,
            )
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Slow down.",
                headers={"Retry-After": "5"},
            )

        # Scan-specific enforcement
        if request.url.path == _SCAN_START_PATH and request.method == _SCAN_METHOD:
            await _enforce_scan_limits()

        return await call_next(request)


# ---------------------------------------------------------------------------
# Scan state management — called by scan route on start/complete/fail
# ---------------------------------------------------------------------------

async def scan_started() -> None:
    """Call when a scan begins. Increments active scan counter."""
    global _active_scans
    async with _scan_lock:
        _active_scans += 1
    logger.info("scan_started", active_scans=_active_scans)


async def scan_finished() -> None:
    """Call when a scan completes or fails. Decrements counter, records time."""
    global _active_scans, _last_scan_completed_at
    async with _scan_lock:
        _active_scans = max(0, _active_scans - 1)
        _last_scan_completed_at = time.monotonic()
    logger.info("scan_finished", active_scans=_active_scans)


def get_scan_status() -> dict:
    """Return current rate-limit state (for /api/status endpoint)."""
    if _last_scan_completed_at:
        elapsed = time.monotonic() - _last_scan_completed_at
        cooldown_remaining = max(0, SCAN_COOLDOWN_SECONDS - elapsed)
    else:
        cooldown_remaining = 0
    return {
        "active_scans": _active_scans,
        "cooldown_remaining_seconds": int(cooldown_remaining),
        "can_start_scan": _active_scans == 0 and cooldown_remaining == 0,
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

async def _enforce_scan_limits() -> None:
    async with _scan_lock:
        if _active_scans >= MAX_CONCURRENT_SCANS:
            logger.warning("scan_blocked_concurrent", active=_active_scans)
            raise HTTPException(
                status_code=429,
                detail="A scan is already in progress. Wait for it to complete.",
                headers={"Retry-After": "60"},
            )

        if _last_scan_completed_at > 0:
            elapsed = time.monotonic() - _last_scan_completed_at
            if elapsed < SCAN_COOLDOWN_SECONDS:
                wait = int(SCAN_COOLDOWN_SECONDS - elapsed)
                logger.warning(
                    "scan_blocked_cooldown",
                    wait_seconds=wait,
                )
                raise HTTPException(
                    status_code=429,
                    detail=f"Cooldown active. Wait {wait} more seconds before starting a new scan.",
                    headers={"Retry-After": str(wait)},
                )


async def _consume_token(ip: str) -> bool:
    """Token bucket: return True if request is allowed, False if rate exceeded."""
    async with _bucket_lock:
        bucket = _ip_buckets[ip]
        now = time.monotonic()
        elapsed = now - bucket["last_refill"]
        bucket["tokens"] = min(
            IP_BUCKET_CAPACITY,
            bucket["tokens"] + elapsed * IP_BUCKET_REFILL_RATE,
        )
        bucket["last_refill"] = now

        if bucket["tokens"] >= 1:
            bucket["tokens"] -= 1
            return True
        return False


def _get_client_ip(request: Request) -> str:
    """Extract real client IP, honoring X-Forwarded-For for local proxies."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"
