import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from database import AsyncSessionLocal, get_db
from models.scan import Scan
from api.schemas import (
    ScanEstimateResponse, ScanStartRequest, ScanStartResponse,
    ScanStatusResponse, RateLimitStatus,
)
from api.middleware.rate_limiter import scan_started, scan_finished, get_scan_status
from services.token_estimator import estimate, estimate_calibrated
from services.checkpoint import init_scan, load as load_scan
from services.logger import get_logger

logger = get_logger("scan_routes")
router = APIRouter()


# ---------------------------------------------------------------------------
# Estimate — no DB needed
# ---------------------------------------------------------------------------

@router.get("/estimate", response_model=ScanEstimateResponse)
async def get_estimate(
    tier: int = 50,
    db: AsyncSession = Depends(get_db),
):
    """
    Pre-flight cost and time estimate for a given tier.
    Calibrated against the last 20 completed scans so the figure tightens
    as historical data accumulates.
    """
    return await estimate_calibrated(tier, db)


@router.get("/status", response_model=RateLimitStatus)
async def rate_limit_status():
    """Current rate-limit state — used by frontend to enable/disable scan button."""
    return get_scan_status()


# ---------------------------------------------------------------------------
# Start scan
# ---------------------------------------------------------------------------

@router.post("/start", response_model=ScanStartResponse, status_code=202)
async def start_scan(
    req: ScanStartRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Create a Scan record and dispatch the pipeline as a background task.

    The rate limiter middleware enforces concurrency + cooldown before this
    handler is reached. Once in, we create the DB record and fire the task.
    """
    # Validate tier
    if req.tier < 1:
        raise HTTPException(status_code=400, detail="tier must be >= 1")

    # Persist the cost/token estimate at scan-start so the calibration loop
    # has something to compare against post-completion. Without these fields
    # populated, _load_calibration_multiplier() filters out every historical
    # scan and the multiplier stays stuck at 1.0 forever.
    try:
        est = await estimate_calibrated(req.tier, db)
        tokens_estimated = est.tokens_estimated
        cost_usd_estimated = est.cost_usd_estimated
    except Exception as e:
        logger.warning("estimate_at_start_failed", error=str(e))
        tokens_estimated = None
        cost_usd_estimated = None

    # Create scan record
    scan = Scan(
        tier=req.tier,
        role_target=req.role_target,
        role_target_source=req.role_target_source or "current_background",
        sources_json=json.dumps(req.sources),
        status="pending",
        tokens_estimated=tokens_estimated,
        cost_usd_estimated=cost_usd_estimated,
    )
    db.add(scan)
    await db.commit()
    await db.refresh(scan)
    scan_id = scan.id

    logger.info("scan_created", scan_id=scan_id, tier=req.tier, role=req.role_target)

    # Mark as in-progress in rate limiter
    await scan_started()

    # Dispatch pipeline as background task
    background_tasks.add_task(
        _run_pipeline_background,
        scan_id=scan_id,
        tier=req.tier,
        role_target=req.role_target or "",
        sources=req.sources,
    )

    return ScanStartResponse(scan_id=scan_id, status="started")


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

@router.get("/{scan_id}/status", response_model=ScanStatusResponse)
async def get_status(
    scan_id: int,
    db: AsyncSession = Depends(get_db),
):
    scan = await _get_scan_or_404(db, scan_id)
    source_progress = None
    if scan.source_progress_json:
        try:
            source_progress = json.loads(scan.source_progress_json)
        except Exception:
            pass

    base_completed_at = None
    if getattr(scan, "base_scan_id", None):
        base = await db.get(Scan, scan.base_scan_id)
        if base:
            base_completed_at = base.completed_at

    return ScanStatusResponse(
        scan_id=scan.id,
        status=scan.status,
        cursor=scan.cursor or 0,
        total_jobs_processed=scan.total_jobs_processed or 0,
        cost_usd_actual=scan.cost_usd_actual,
        tokens_actual=scan.tokens_actual,
        triggered_at=scan.triggered_at,
        completed_at=scan.completed_at,
        source_progress=source_progress,
        base_scan_id=getattr(scan, "base_scan_id", None),
        base_completed_at=base_completed_at,
        nlp_cursor=getattr(scan, "nlp_cursor", None),
        displacement_cursor=getattr(scan, "displacement_cursor", None),
        current_operation=getattr(scan, "current_operation", None),
    )


# ---------------------------------------------------------------------------
# Server-Sent Events stream — replaces polling /status every 2 seconds.
# Emits a JSON payload every second so the frontend sees live progress
# (operation message, NLP cursor, displacement cursor) instead of a
# frozen percentage during the long stages.
# ---------------------------------------------------------------------------

@router.get("/{scan_id}/stream")
async def scan_progress_stream(scan_id: int):
    """
    Server-Sent Events stream of scan status. Frontend opens an EventSource
    against this URL; messages arrive whenever the pipeline writes new
    progress. Stream closes on completion / failure / cancellation.
    """
    async def event_generator():
        last_payload = None
        while True:
            try:
                async with AsyncSessionLocal() as session:
                    scan = await session.get(Scan, scan_id)
                    if scan is None:
                        yield 'event: error\ndata: {"error":"scan not found"}\n\n'
                        return

                    base_completed_at = None
                    if getattr(scan, "base_scan_id", None):
                        base = await session.get(Scan, scan.base_scan_id)
                        if base and base.completed_at:
                            base_completed_at = base.completed_at.isoformat()

                    progress = None
                    if scan.source_progress_json:
                        try:
                            progress = json.loads(scan.source_progress_json)
                        except Exception:
                            progress = None

                    payload = {
                        "scan_id": scan.id,
                        "status": scan.status,
                        "cursor": scan.cursor or 0,
                        "total_jobs_processed": scan.total_jobs_processed or 0,
                        "tokens_actual": scan.tokens_actual,
                        "cost_usd_actual": scan.cost_usd_actual,
                        "current_operation": getattr(scan, "current_operation", None),
                        "nlp_cursor": getattr(scan, "nlp_cursor", None),
                        "displacement_cursor": getattr(scan, "displacement_cursor", None),
                        "base_scan_id": getattr(scan, "base_scan_id", None),
                        "base_completed_at": base_completed_at,
                        "source_progress": progress,
                    }

                    # Only emit when something actually changed — keeps the
                    # stream quiet during cache-hit-heavy stages.
                    if payload != last_payload:
                        yield f"data: {json.dumps(payload, default=str)}\n\n"
                        last_payload = payload

                    if scan.status in ("completed", "failed", "cancelled"):
                        return
            except Exception as e:
                yield f'event: error\ndata: {{"error":{json.dumps(str(e))}}}\n\n'
                return

            await asyncio.sleep(1)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # disable nginx buffering if proxied
        },
    )


# ---------------------------------------------------------------------------
# Resume interrupted scan
# ---------------------------------------------------------------------------

@router.post("/{scan_id}/resume", response_model=ScanStartResponse)
async def resume_scan(
    scan_id: int,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Resume a failed or cancelled scan from its last checkpoint cursor.
    Only allowed if the scan failed/cancelled within the last 24 hours.
    """
    import datetime
    scan = await _get_scan_or_404(db, scan_id)

    if scan.status not in ("failed", "cancelled"):
        raise HTTPException(
            status_code=409,
            detail=f"Scan {scan_id} is in '{scan.status}' state — can only resume failed or cancelled scans.",
        )

    cutoff = datetime.datetime.utcnow() - datetime.timedelta(hours=24)
    if scan.triggered_at and scan.triggered_at < cutoff:
        raise HTTPException(
            status_code=409,
            detail="Scan is older than 24 hours — start a fresh scan instead.",
        )

    import json as _json
    sources = _json.loads(scan.sources_json) if scan.sources_json else ["greenhouse", "lever"]
    scan.status = "pending"
    await db.commit()

    await scan_started()
    background_tasks.add_task(
        _run_pipeline_background,
        scan_id=scan_id,
        tier=scan.tier,
        role_target=scan.role_target or "",
        sources=sources,
    )
    logger.info("scan_resumed", scan_id=scan_id, cursor=scan.cursor)
    return ScanStartResponse(scan_id=scan_id, status="resumed")


# ---------------------------------------------------------------------------
# Cancel
# ---------------------------------------------------------------------------

@router.post("/{scan_id}/cancel")
async def cancel_scan(
    scan_id: int,
    db: AsyncSession = Depends(get_db),
):
    scan = await _get_scan_or_404(db, scan_id)
    if scan.status not in ("pending", "running"):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot cancel scan in '{scan.status}' state.",
        )
    scan.status = "cancelled"
    await db.commit()
    await scan_finished()
    logger.info("scan_cancelled", scan_id=scan_id)
    return {"status": "cancelled", "scan_id": scan_id}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_scan_or_404(db: AsyncSession, scan_id: int) -> Scan:
    result = await db.execute(select(Scan).where(Scan.id == scan_id))
    scan = result.scalar_one_or_none()
    if not scan:
        raise HTTPException(status_code=404, detail=f"Scan {scan_id} not found.")
    return scan


async def _run_pipeline_background(
    scan_id: int,
    tier: int,
    role_target: str,
    sources: list[str],
) -> None:
    """
    Run the full pipeline as a FastAPI background task.
    In production this would be dispatched to Celery. For now, runs inline.
    """
    from database import AsyncSessionLocal
    from agents.orchestrator import Orchestrator

    try:
        async with AsyncSessionLocal() as db:
            orchestrator = Orchestrator()
            await orchestrator.run(
                scan_id=scan_id,
                tier=tier,
                role_target=role_target,
                sources=sources,
                db=db,
            )
    except Exception as e:
        logger.error("pipeline_failed", scan_id=scan_id, error=str(e))
        # Mark scan as failed in DB
        try:
            async with AsyncSessionLocal() as db:
                result = await db.execute(select(Scan).where(Scan.id == scan_id))
                scan = result.scalar_one_or_none()
                if scan:
                    scan.status = "failed"
                    await db.commit()
        except Exception:
            pass
    finally:
        await scan_finished()
