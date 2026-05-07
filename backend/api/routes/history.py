import json
from collections import defaultdict
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from database import get_db
from models.scan import Scan
from models.skill import Skill, SkillHistory
from api.schemas import ScanSummary, VelocitySignal, DriftRecord, ClusterUrgency

router = APIRouter()


class VelocityAlert(BaseModel):
    canonical_name: str
    trend: str  # rising | fading | spike | stable
    current_pct: float
    prior_pct: float
    delta: float
    alert_level: str  # info | warning | critical
    message: str
    apply_window: Optional[bool] = False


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


@router.get("/alerts", response_model=List[VelocityAlert])
async def get_alerts(
    db: AsyncSession = Depends(get_db),
):
    """
    Velocity alerts: classify skills as rising/fading/spike/stable with alert levels.
    Apply-window flag set when: rising + frequency 15-45% (opportunity window).
    """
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

    current_result = await db.execute(select(Skill).where(Skill.scan_id == current_scan.id))
    current_skills = {s.canonical_name: s for s in current_result.scalars().all()}

    prior_result = await db.execute(select(Skill).where(Skill.scan_id == prior_scan.id))
    prior_skills = {s.canonical_name: s for s in prior_result.scalars().all()}

    alerts: list[VelocityAlert] = []
    for cn, curr in current_skills.items():
        if cn not in prior_skills:
            continue
        prior = prior_skills[cn]
        curr_pct = curr.frequency_pct or 0.0
        prior_pct = prior.frequency_pct or 0.0
        delta = round(curr_pct - prior_pct, 1)

        if delta >= 10:
            trend, alert_level = "spike", "critical"
            msg = f"{cn} spiked +{delta:.1f}% — urgent market signal"
        elif delta >= 3:
            trend, alert_level = "rising", "warning"
            msg = f"{cn} rising +{delta:.1f}% — growing demand"
        elif delta <= -5:
            trend, alert_level = "fading", "warning"
            msg = f"{cn} fading {delta:.1f}% — declining relevance"
        elif delta <= -10:
            trend, alert_level = "fading", "critical"
            msg = f"{cn} sharply declining {delta:.1f}%"
        else:
            trend, alert_level = "stable", "info"
            msg = f"{cn} stable ({delta:+.1f}%)"

        apply_window = (
            trend in ("rising", "spike")
            and 15.0 <= curr_pct <= 45.0
        )

        alerts.append(VelocityAlert(
            canonical_name=cn,
            trend=trend,
            current_pct=curr_pct,
            prior_pct=prior_pct,
            delta=delta,
            alert_level=alert_level,
            message=msg,
            apply_window=apply_window,
        ))

    alerts.sort(key=lambda a: abs(a.delta), reverse=True)
    return alerts


@router.get("/clusters", response_model=List[ClusterUrgency])
async def get_clusters(
    db: AsyncSession = Depends(get_db),
):
    """
    Cluster-level urgency aggregated from the most recent completed scan's skills.
    """
    scan_result = await db.execute(
        select(Scan)
        .where(Scan.status == "completed")
        .order_by(desc(Scan.triggered_at))
        .limit(1)
    )
    scan = scan_result.scalar_one_or_none()
    if scan is None:
        return []

    skill_result = await db.execute(select(Skill).where(Skill.scan_id == scan.id))
    skills = skill_result.scalars().all()

    grouped: dict[str, list[Skill]] = defaultdict(list)
    for s in skills:
        cid = s.cluster_id or "cluster_0_other"
        grouped[cid].append(s)

    result = []
    for cluster_id, cluster_skills in grouped.items():
        urgency_values = [s.urgency_score or 5.0 for s in cluster_skills]
        avg_urgency = sum(urgency_values) / len(urgency_values)
        parts = cluster_id.split("_", 2)
        cluster_name = parts[2].replace("_", " ").title() if len(parts) > 2 else cluster_id
        result.append(ClusterUrgency(
            cluster_id=cluster_id,
            cluster_name=cluster_name,
            skills=[s.canonical_name for s in cluster_skills],
            urgency_now=round(avg_urgency, 1),
            urgency_6m=round(min(10.0, avg_urgency * 1.1), 1),
            urgency_12m=round(min(10.0, avg_urgency * 1.2), 1),
            urgency_24m=round(min(10.0, avg_urgency * 1.35), 1),
        ))

    result.sort(key=lambda c: c.urgency_now, reverse=True)
    # Merge clusters with only 1 skill into an "Other" bucket to reduce noise
    top = [c for c in result if len(c.skills) > 1]
    singles = [c for c in result if len(c.skills) == 1]
    if singles:
        avg_u = sum(c.urgency_now for c in singles) / len(singles)
        top.append(ClusterUrgency(
            cluster_id="cluster_other",
            cluster_name="Other Skills",
            skills=[s for c in singles for s in c.skills],
            urgency_now=round(avg_u, 1),
            urgency_6m=round(min(10.0, avg_u * 1.1), 1),
            urgency_12m=round(min(10.0, avg_u * 1.2), 1),
            urgency_24m=round(min(10.0, avg_u * 1.35), 1),
        ))
    top.sort(key=lambda c: c.urgency_now, reverse=True)
    return top[:10]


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
