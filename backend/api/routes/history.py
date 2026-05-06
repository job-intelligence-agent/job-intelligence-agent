import json
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from database import get_db
from models.scan import Scan
from models.skill import Skill, SkillHistory
from api.schemas import ScanSummary, VelocitySignal, DriftRecord

router = APIRouter()


@router.get("/scans", response_model=List[ScanSummary])
async def list_scans(
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """List all past scans, most recent first."""
    result = await db.execute(
        select(Scan).order_by(desc(Scan.triggered_at)).limit(limit)
    )
    scans = result.scalars().all()
    return [
        ScanSummary(
            id=s.id,
            status=s.status,
            tier=s.tier,
            role_target=s.role_target,
            triggered_at=s.triggered_at,
            completed_at=s.completed_at,
            total_jobs_processed=s.total_jobs_processed or 0,
            cost_usd_actual=s.cost_usd_actual,
        )
        for s in scans
    ]


@router.get("/velocity", response_model=List[VelocitySignal])
async def get_velocity(
    skill: Optional[str] = None,
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """
    Skill frequency velocity: compare the two most recent completed scans.
    Filter by canonical skill name if desired.
    """
    # Fetch two most recent completed scans
    scan_result = await db.execute(
        select(Scan)
        .where(Scan.status == "completed")
        .order_by(desc(Scan.triggered_at))
        .limit(2)
    )
    completed_scans = scan_result.scalars().all()

    if len(completed_scans) < 2:
        return []

    current_scan, prior_scan = completed_scans[0], completed_scans[1]

    # Load skill data for both scans
    query = select(Skill).where(Skill.scan_id == current_scan.id)
    if skill:
        query = query.where(Skill.canonical_name == skill)
    current_result = await db.execute(query)
    current_skills = {s.canonical_name: s for s in current_result.scalars().all()}

    prior_result = await db.execute(
        select(Skill).where(Skill.scan_id == prior_scan.id)
    )
    prior_skills = {s.canonical_name: s for s in prior_result.scalars().all()}

    signals = []
    for cn, curr in current_skills.items():
        if cn not in prior_skills:
            continue
        prior = prior_skills[cn]
        curr_pct = curr.frequency_pct or 0.0
        prior_pct = prior.frequency_pct or 0.0
        delta = round(curr_pct - prior_pct, 1)
        trend = "rising" if delta > 2 else "falling" if delta < -2 else "stable"
        signals.append(VelocitySignal(
            canonical_name=cn,
            current_pct=curr_pct,
            prior_pct=prior_pct,
            delta=delta,
            trend=trend,
        ))

    # Sort by absolute delta descending
    signals.sort(key=lambda x: abs(x.delta), reverse=True)
    return signals[:limit]


@router.get("/drift", response_model=List[DriftRecord])
async def get_drift(
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    """
    Resume drift score over time — one record per completed scan.
    Drift score is stored in source_progress_json under 'drift_score' key.
    """
    result = await db.execute(
        select(Scan)
        .where(Scan.status == "completed", Scan.source_progress_json.isnot(None))
        .order_by(desc(Scan.triggered_at))
        .limit(limit)
    )
    scans = result.scalars().all()

    records = []
    for s in scans:
        try:
            progress = json.loads(s.source_progress_json or "{}")
            drift = progress.get("drift_score")
            if drift is not None:
                records.append(DriftRecord(
                    scan_id=s.id,
                    drift_score=float(drift),
                    recorded_at=s.completed_at,
                ))
        except Exception:
            continue

    return records
