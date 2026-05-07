"""
Admin routes — system health, key management, token usage, log stream.
Protected by simple bearer token from settings.ADMIN_SECRET.
"""
import json
import asyncio
from typing import Optional, List
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Header, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func

from database import get_db
from models.scan import Scan
from models.job import Job
from models.skill import Skill
from models.resume import Resume
from services.key_vault import KeyVault
from services.logger import get_logger
from services import source_health as source_health_svc
from config import settings
from scrapers.env_detect import detect as detect_env

router = APIRouter()
logger = get_logger("admin")

_log_buffer: list[dict] = []
_MAX_LOG_BUFFER = 500


def _check_auth(authorization: Optional[str] = Header(None)):
    secret = getattr(settings, "ADMIN_SECRET", None)
    if secret:
        if not authorization or authorization != f"Bearer {secret}":
            raise HTTPException(status_code=401, detail="Unauthorized")


# ---------------------------------------------------------------------------
# System health
# ---------------------------------------------------------------------------

class SystemHealth(BaseModel):
    status: str
    db_ok: bool
    key_vault_ok: bool
    active_scans: int
    total_scans: int
    total_jobs: int
    total_resumes: int
    uptime_seconds: Optional[float] = None


_START_TIME = datetime.utcnow()


@router.get("/system-health", response_model=SystemHealth)
async def system_health(
    db: AsyncSession = Depends(get_db),
    authorization: Optional[str] = Header(None),
):
    _check_auth(authorization)
    try:
        active_result = await db.execute(
            select(func.count(Scan.id)).where(Scan.status.in_(["pending", "running"]))
        )
        active_scans = active_result.scalar_one()

        total_scans_result = await db.execute(select(func.count(Scan.id)))
        total_scans = total_scans_result.scalar_one()

        total_jobs_result = await db.execute(select(func.count(Job.id)))
        total_jobs = total_jobs_result.scalar_one()

        total_resumes_result = await db.execute(select(func.count(Resume.id)))
        total_resumes = total_resumes_result.scalar_one()

        vault = KeyVault()
        key_vault_ok = vault.available

        uptime = (datetime.utcnow() - _START_TIME).total_seconds()

        return SystemHealth(
            status="ok",
            db_ok=True,
            key_vault_ok=key_vault_ok,
            active_scans=active_scans,
            total_scans=total_scans,
            total_jobs=total_jobs,
            total_resumes=total_resumes,
            uptime_seconds=uptime,
        )
    except Exception as e:
        logger.error("health_check_failed", error=str(e))
        return SystemHealth(
            status="degraded",
            db_ok=False,
            key_vault_ok=False,
            active_scans=0,
            total_scans=0,
            total_jobs=0,
            total_resumes=0,
        )


# ---------------------------------------------------------------------------
# Environment / scraper-coverage warnings
# ---------------------------------------------------------------------------

class EnvironmentInfo(BaseModel):
    platform: str
    residential_ip: bool
    warnings: List[str]


@router.get("/environment", response_model=EnvironmentInfo)
async def environment_info(authorization: Optional[str] = Header(None)):
    """
    Returns the runtime platform (wsl2, docker-host, docker-bridge, etc.)
    and any warnings the user should see about scraper coverage.
    The Admin page surfaces `warnings` so silent failures become visible.
    """
    _check_auth(authorization)
    env = detect_env()
    return EnvironmentInfo(
        platform=env.platform,
        residential_ip=env.residential_ip,
        warnings=list(env.warnings),
    )


# ---------------------------------------------------------------------------
# Source health
# ---------------------------------------------------------------------------

class SourceHealthRecord(BaseModel):
    source: str
    status: str
    last_checked: Optional[str] = None
    jobs_returned: Optional[int] = None
    duration_seconds: Optional[int] = None
    consecutive_failures: int
    error_message: Optional[str] = None


@router.get("/source-health", response_model=List[SourceHealthRecord])
async def source_health_endpoint(authorization: Optional[str] = Header(None)):
    """Per-source health for the Admin dashboard. Surfaces silent failures."""
    _check_auth(authorization)
    records = await source_health_svc.get_all()
    return [SourceHealthRecord(**r) for r in records]


# ---------------------------------------------------------------------------
# Token usage
# ---------------------------------------------------------------------------

class TokenUsageRecord(BaseModel):
    scan_id: int
    tokens_actual: Optional[int]
    cost_usd_actual: Optional[float]
    triggered_at: Optional[datetime]


@router.get("/token-usage", response_model=List[TokenUsageRecord])
async def get_token_usage(
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    authorization: Optional[str] = Header(None),
):
    _check_auth(authorization)
    result = await db.execute(
        select(Scan)
        .where(Scan.status == "completed")
        .order_by(desc(Scan.triggered_at))
        .limit(limit)
    )
    scans = result.scalars().all()
    return [
        TokenUsageRecord(
            scan_id=s.id,
            tokens_actual=s.tokens_actual,
            cost_usd_actual=s.cost_usd_actual,
            triggered_at=s.triggered_at,
        )
        for s in scans
    ]


# ---------------------------------------------------------------------------
# Key management
# ---------------------------------------------------------------------------

class KeyStatus(BaseModel):
    role: str
    count: int
    available: int


@router.get("/keys", response_model=List[KeyStatus])
async def list_keys(authorization: Optional[str] = Header(None)):
    _check_auth(authorization)
    vault = KeyVault()
    total = len(vault._keys)
    active = vault.active_count
    return [KeyStatus(role="pool", count=total, available=active)]


# ---------------------------------------------------------------------------
# Override cooldown
# ---------------------------------------------------------------------------

@router.post("/scan/override-cooldown")
async def override_cooldown(authorization: Optional[str] = Header(None)):
    _check_auth(authorization)
    import api.middleware.rate_limiter as rl
    rl._last_scan_completed_at = 0.0
    logger.info("cooldown_overridden_by_admin")
    return {"status": "ok", "message": "Cooldown cleared"}


# ---------------------------------------------------------------------------
# Log stream (SSE)
# ---------------------------------------------------------------------------

@router.get("/log-stream")
async def log_stream(authorization: Optional[str] = Header(None)):
    """Server-Sent Events stream of recent structured log lines."""
    _check_auth(authorization)

    async def generate():
        sent = 0
        while True:
            if sent < len(_log_buffer):
                for entry in _log_buffer[sent:]:
                    yield f"data: {json.dumps(entry)}\n\n"
                sent = len(_log_buffer)
            await asyncio.sleep(0.5)

    return StreamingResponse(generate(), media_type="text/event-stream")


def append_log(entry: dict):
    """Called by the logging hook to add entries to the buffer."""
    _log_buffer.append(entry)
    if len(_log_buffer) > _MAX_LOG_BUFFER:
        _log_buffer.pop(0)
