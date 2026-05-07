"""
Checkpoint system — scan progress written to DB after every completed job.
Failure never loses work. On restart, scan resumes from cursor position.

Per-source progress tracked separately so a blocked source doesn't
prevent resuming work on other sources.
"""
import json
import datetime
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from models.scan import Scan
from services.logger import get_logger

logger = get_logger("checkpoint")


# ---------------------------------------------------------------------------
# Source progress helpers
# ---------------------------------------------------------------------------

def _load_source_progress(scan: Scan) -> dict:
    if scan.source_progress_json:
        return json.loads(scan.source_progress_json)
    return {}


def _dump_source_progress(progress: dict) -> str:
    return json.dumps(progress)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def init_scan(
    db: AsyncSession,
    scan_id: int,
    sources: list[str],
    tier: int,
) -> None:
    """
    Called when a scan starts. Initialises per-source progress tracking.
    Sets status → in_progress.
    """
    scan = await db.get(Scan, scan_id)
    if not scan:
        raise ValueError(f"Scan {scan_id} not found")

    # Per-source `total` is the actual cap each source will fetch, not the
    # global tier. The dispatcher uses `max(5, tier // len(sources))` so we
    # mirror that here. Previously we wrote `total=tier` which made the UI
    # claim each of 8 sources would fetch 100 jobs (8x reality).
    per_source_cap = max(5, tier // max(1, len(sources)))
    source_progress = {
        source: {"done": 0, "total": per_source_cap, "status": "pending"}
        for source in sources
    }

    scan.status = "in_progress"
    scan.source_progress_json = _dump_source_progress(source_progress)
    scan.cursor = 0
    await db.commit()
    logger.info("scan_initialised", scan_id=scan_id, sources=sources, tier=tier)


async def save(
    db: AsyncSession,
    scan_id: int,
    cursor: int,
    source: Optional[str] = None,
    jobs_done_for_source: Optional[int] = None,
    source_status: Optional[str] = None,
) -> None:
    """
    Write progress after each completed job. Called immediately — never batched.
    cursor = index of last successfully processed job across all sources.
    """
    scan = await db.get(Scan, scan_id)
    if not scan:
        raise ValueError(f"Scan {scan_id} not found")

    scan.cursor = cursor
    scan.total_jobs_processed = cursor

    if source and jobs_done_for_source is not None:
        progress = _load_source_progress(scan)
        if source in progress:
            progress[source]["done"] = jobs_done_for_source
            if source_status:
                progress[source]["status"] = source_status
        scan.source_progress_json = _dump_source_progress(progress)

    await db.commit()


async def mark_source_complete(
    db: AsyncSession,
    scan_id: int,
    source: str,
    jobs_scraped: int,
) -> None:
    scan = await db.get(Scan, scan_id)
    if not scan:
        return
    progress = _load_source_progress(scan)
    if source in progress:
        progress[source]["done"] = jobs_scraped
        progress[source]["status"] = "complete"
    scan.source_progress_json = _dump_source_progress(progress)
    await db.commit()
    logger.info("source_complete", scan_id=scan_id, source=source, jobs=jobs_scraped)


async def mark_source_blocked(
    db: AsyncSession,
    scan_id: int,
    source: str,
    reason: str,
) -> None:
    scan = await db.get(Scan, scan_id)
    if not scan:
        return
    progress = _load_source_progress(scan)
    if source in progress:
        progress[source]["status"] = f"blocked:{reason}"
    scan.source_progress_json = _dump_source_progress(progress)
    await db.commit()
    logger.warning("source_blocked", scan_id=scan_id, source=source, reason=reason)


async def set_stage(db: AsyncSession, scan_id: int, stage: str) -> None:
    """Write current pipeline stage into source_progress_json for live UI polling."""
    scan = await db.get(Scan, scan_id)
    if not scan:
        return
    progress = _load_source_progress(scan)
    progress["current_stage"] = stage
    scan.source_progress_json = _dump_source_progress(progress)
    await db.commit()


_STAGE_TO_CURSOR_COL = {
    "nlp": "nlp_cursor",
    "displacement": "displacement_cursor",
}


async def update_job_cursor(
    db: AsyncSession,
    scan_id: int,
    stage: str,
    cursor: int,
    total: Optional[int] = None,
) -> None:
    """
    Write the per-stage progress cursor (index of last completed item).
    `stage` ∈ {"nlp", "displacement"}.
    Total (when supplied) is appended to source_progress_json so SSE can
    render exact "47/100" progress strings.
    Failures are logged but never raised — checkpointing must not break the
    pipeline.
    """
    col = _STAGE_TO_CURSOR_COL.get(stage)
    if not col:
        return
    try:
        scan = await db.get(Scan, scan_id)
        if not scan:
            return
        setattr(scan, col, cursor)
        if total is not None:
            progress = _load_source_progress(scan)
            progress.setdefault("stage_progress", {})[stage] = {
                "cursor": cursor,
                "total": total,
            }
            scan.source_progress_json = _dump_source_progress(progress)
        await db.commit()
    except Exception as e:
        logger.warning(
            "cursor_update_failed",
            scan_id=scan_id,
            stage=stage,
            cursor=cursor,
            error=str(e),
        )


async def set_operation(db: AsyncSession, scan_id: int, operation: str) -> None:
    """
    Write a human-readable description of the current operation. Used by SSE
    so the user sees text like "Scoring AI risk for 'threat modeling'..."
    instead of a frozen progress bar.
    """
    try:
        scan = await db.get(Scan, scan_id)
        if not scan:
            return
        scan.current_operation = (operation or "")[:512]
        await db.commit()
    except Exception as e:
        logger.warning("operation_update_failed", scan_id=scan_id, error=str(e))


async def complete(db: AsyncSession, scan_id: int, tokens_actual: int, cost_usd: float) -> None:
    """Mark scan as completed with final token/cost actuals."""
    scan = await db.get(Scan, scan_id)
    if not scan:
        return
    scan.status = "completed"
    scan.completed_at = datetime.datetime.utcnow()
    scan.tokens_actual = tokens_actual
    scan.cost_usd_actual = cost_usd
    # Clear in-flight operation message — the scan is done, "Assembling
    # report..." would be misleading on a completed scan.
    scan.current_operation = "Scan complete"
    # Update stage to "completed" so live progress bar shows 100%
    progress = _load_source_progress(scan)
    progress["current_stage"] = "completed"
    scan.source_progress_json = _dump_source_progress(progress)
    await db.commit()
    logger.info(
        "scan_completed",
        scan_id=scan_id,
        tokens_actual=tokens_actual,
        cost_usd=cost_usd,
    )


async def fail(db: AsyncSession, scan_id: int, reason: str) -> None:
    """Mark scan as failed. Cursor is preserved — can be resumed."""
    scan = await db.get(Scan, scan_id)
    if not scan:
        return
    scan.status = "failed"
    scan.error_message = reason[:1000] if reason else None
    progress = _load_source_progress(scan)
    progress["current_stage"] = "failed"
    scan.source_progress_json = _dump_source_progress(progress)
    await db.commit()
    logger.error("scan_failed", scan_id=scan_id, reason=reason)


async def load(db: AsyncSession, scan_id: int) -> Optional[dict]:
    """
    Load checkpoint state. Returns None if scan doesn't exist.
    Used on restart to resume from last cursor position.
    """
    scan = await db.get(Scan, scan_id)
    if not scan:
        return None
    return {
        "scan_id": scan_id,
        "status": scan.status,
        "cursor": scan.cursor,
        "total_jobs_processed": scan.total_jobs_processed,
        "source_progress": _load_source_progress(scan),
    }


async def cancel(db: AsyncSession, scan_id: int) -> None:
    """Graceful cancel — preserves checkpoint so scan can be inspected."""
    scan = await db.get(Scan, scan_id)
    if not scan:
        return
    scan.status = "cancelled"
    scan.completed_at = datetime.datetime.utcnow()
    await db.commit()
    logger.info("scan_cancelled", scan_id=scan_id, cursor=scan.cursor)
