"""
Source health tracker — records per-source operational status so silent
scraper failures become visible on the Admin dashboard.

Records:
  - status: healthy | degraded | failed | unknown
  - jobs_returned: how many jobs the last fetch produced
  - duration_seconds: how long the last fetch took
  - consecutive_failures: counter incremented on each failure, reset on success
  - error_message: the last failure reason, if any

Failure thresholds:
  - 1-2 consecutive failures: status = degraded
  - 3+ consecutive failures: status = failed (warning banner shown to user)

The tracker creates its own short-lived session so callers don't need to
thread DB sessions through scraper code paths. Failures here are NEVER
allowed to propagate out — health-tracking is observability, not load-bearing.
"""
from __future__ import annotations

import datetime
from typing import Optional

from sqlalchemy import select

from database import AsyncSessionLocal
from models.source_health import SourceHealth
from services.logger import get_logger

logger = get_logger("source_health")


async def record_attempt(
    source: str,
    success: bool,
    jobs_returned: int = 0,
    duration_seconds: Optional[float] = None,
    error: Optional[str] = None,
) -> None:
    """Record a single scrape attempt's outcome. Never raises."""
    try:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(SourceHealth).where(SourceHealth.source == source)
            )
            row = result.scalar_one_or_none()

            if row is None:
                row = SourceHealth(source=source, consecutive_failures=0)
                session.add(row)

            row.last_checked = datetime.datetime.utcnow()
            row.jobs_returned = jobs_returned
            row.duration_seconds = (
                int(duration_seconds) if duration_seconds is not None else None
            )

            if success:
                # A "successful" call that returned 0 jobs in <5 seconds is
                # almost certainly a silently-caught error inside the
                # scraper (jobspy swallows API errors and returns []). Mark
                # those as `degraded` so the Admin page surfaces them
                # instead of pretending everything is fine.
                fast_empty = (
                    jobs_returned == 0
                    and duration_seconds is not None
                    and duration_seconds < 5
                )
                if fast_empty:
                    row.consecutive_failures = (row.consecutive_failures or 0) + 1
                    row.error_message = (
                        "Returned 0 jobs in <5s — likely a silent failure "
                        "(API error, block, or empty response)."
                    )
                    row.status = (
                        "failed" if row.consecutive_failures >= 3 else "degraded"
                    )
                else:
                    row.status = "healthy"
                    row.consecutive_failures = 0
                    row.error_message = None
            else:
                row.consecutive_failures = (row.consecutive_failures or 0) + 1
                row.error_message = (error or "")[:1024]
                if row.consecutive_failures >= 3:
                    row.status = "failed"
                else:
                    row.status = "degraded"

            await session.commit()
    except Exception as e:
        # Health tracking must never break the pipeline.
        logger.warning("source_health_write_failed", source=source, error=str(e))


async def get_all() -> list[dict]:
    """Return all source health records as plain dicts. Never raises."""
    try:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(SourceHealth).order_by(SourceHealth.source)
            )
            rows = result.scalars().all()
            return [
                {
                    "source": r.source,
                    "status": r.status,
                    "last_checked": (
                        r.last_checked.isoformat() if r.last_checked else None
                    ),
                    "jobs_returned": r.jobs_returned,
                    "duration_seconds": r.duration_seconds,
                    "consecutive_failures": r.consecutive_failures,
                    "error_message": r.error_message,
                }
                for r in rows
            ]
    except Exception as e:
        logger.warning("source_health_read_failed", error=str(e))
        return []


async def get_failing_sources(failure_threshold: int = 3) -> list[str]:
    """Return source names with >= threshold consecutive failures."""
    health = await get_all()
    return [
        h["source"]
        for h in health
        if (h.get("consecutive_failures") or 0) >= failure_threshold
    ]
