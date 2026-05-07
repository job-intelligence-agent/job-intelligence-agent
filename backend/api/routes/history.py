import json
from collections import defaultdict
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func

from database import get_db
from models.scan import Scan
from models.skill import Skill, SkillHistory
from models.skill_observation import SkillObservation
from api.schemas import (
    ScanSummary, VelocitySignal, DriftRecord, ClusterUrgency,
    HiringTimelinePoint, HiringTimelineResponse,
    InterestSignal, InterestVsHiringResponse,
)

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

    # Count completed scans — only emit future-horizon projections when we
    # have enough historical data (≥3 scans) to fit a real trend. Until then
    # urgency_6m/12m/24m stay null. Previous behaviour multiplied urgency_now
    # by hardcoded growth factors (1.1, 1.2, 1.35) which is invented data,
    # not a forecast.
    historical_count_result = await db.execute(
        select(func.count(Scan.id)).where(Scan.status == "completed")
    )
    have_enough_history = (historical_count_result.scalar_one() or 0) >= 3

    result = []
    for cluster_id, cluster_skills in grouped.items():
        urgency_values = [s.urgency_score or 5.0 for s in cluster_skills]
        avg_urgency = sum(urgency_values) / len(urgency_values)
        parts = cluster_id.split("_", 2)
        cluster_name = (
            parts[2].replace("_", " ").title() if len(parts) > 2 else cluster_id
        )
        # Singleton clusters keep the actual skill name instead of being
        # tossed into an "Other Skills" black hole. The user wants to know
        # *which* skills, not a useless aggregate.
        if len(cluster_skills) == 1 and cluster_name.lower() in (
            "other", "0 other", "cluster 0 other",
        ):
            cluster_name = cluster_skills[0].canonical_name.title()
        result.append(ClusterUrgency(
            cluster_id=cluster_id,
            cluster_name=cluster_name,
            skills=[s.canonical_name for s in cluster_skills],
            urgency_now=round(avg_urgency, 1),
            urgency_6m=None,    # populated by Phase 2 once skill_observations land
            urgency_12m=None,
            urgency_24m=None,
        ))

    result.sort(key=lambda c: c.urgency_now, reverse=True)
    return result[:10]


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


# ---------------------------------------------------------------------------
# Hiring timeline — real weekly frequencies from skill_observations
# ---------------------------------------------------------------------------

@router.get("/hiring-timeline", response_model=HiringTimelineResponse)
async def get_hiring_timeline(
    weeks: int = Query(12, ge=2, le=52, description="how many weeks of history"),
    top_skills: int = Query(10, ge=1, le=30, description="how many skills to include"),
    db: AsyncSession = Depends(get_db),
):
    """
    Real hiring timeline computed from posted_at across all accumulated
    scans. Replaces the previous synthetic 5-point "8w ago…Today" chart.

    Returns weekly bucketed frequencies for the top N skills by total
    observation count. Empty list when fewer than 2 weeks of data exist.
    """
    import datetime
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(weeks=weeks)

    # Total observations in window — used for normalising frequency_pct
    total_result = await db.execute(
        select(func.count(SkillObservation.id))
        .where(SkillObservation.posted_at_week >= cutoff)
    )
    total_obs = total_result.scalar_one() or 0

    if total_obs == 0:
        return HiringTimelineResponse(
            weeks=[], skills=[], points=[], total_observations=0,
            note="No hiring history yet — run more scans to build the timeline.",
        )

    # Find top skills by observation count in window
    top_result = await db.execute(
        select(SkillObservation.canonical_name, func.count(SkillObservation.id).label("c"))
        .where(SkillObservation.posted_at_week >= cutoff)
        .group_by(SkillObservation.canonical_name)
        .order_by(desc("c"))
        .limit(top_skills)
    )
    top_skill_names = [r[0] for r in top_result.fetchall()]

    if not top_skill_names:
        return HiringTimelineResponse(
            weeks=[], skills=[], points=[], total_observations=0,
            note="No skills observed in the requested window.",
        )

    # Per-week observation totals (denominator for frequency_pct per week)
    week_total_result = await db.execute(
        select(SkillObservation.posted_at_week, func.count(SkillObservation.id))
        .where(SkillObservation.posted_at_week >= cutoff)
        .group_by(SkillObservation.posted_at_week)
        .order_by(SkillObservation.posted_at_week)
    )
    week_totals: dict[datetime.datetime, int] = {
        w: c for w, c in week_total_result.fetchall()
    }
    weeks_sorted = sorted(week_totals.keys())

    # Per-(skill, week) observation count
    skill_week_result = await db.execute(
        select(
            SkillObservation.canonical_name,
            SkillObservation.posted_at_week,
            func.count(SkillObservation.id),
        )
        .where(
            SkillObservation.posted_at_week >= cutoff,
            SkillObservation.canonical_name.in_(top_skill_names),
        )
        .group_by(
            SkillObservation.canonical_name, SkillObservation.posted_at_week
        )
    )

    points: list[HiringTimelinePoint] = []
    for canon, week, count in skill_week_result.fetchall():
        denom = week_totals.get(week) or 1
        points.append(HiringTimelinePoint(
            week=week.date().isoformat(),
            canonical_name=canon,
            job_count=count,
            frequency_pct=round(count / denom * 100, 1),
        ))

    note = None
    if len(weeks_sorted) < 3:
        note = (
            f"Only {len(weeks_sorted)} week(s) of hiring data so far. "
            "Trend lines become meaningful after ~4 weeks of accumulated scans."
        )

    return HiringTimelineResponse(
        weeks=[w.date().isoformat() for w in weeks_sorted],
        skills=top_skill_names,
        points=points,
        total_observations=total_obs,
        note=note,
    )


# ---------------------------------------------------------------------------
# Interest vs Hiring — combined external + internal signal view (Phase 3)
# ---------------------------------------------------------------------------

@router.get("/interest-vs-hiring", response_model=InterestVsHiringResponse)
async def get_interest_vs_hiring(
    weeks: int = Query(12, ge=2, le=52),
    top_skills: int = Query(8, ge=1, le=15),
    db: AsyncSession = Depends(get_db),
):
    """
    Combined view: real hiring timeline (from skill_observations) plus
    external interest signals (HN, GitHub, SO, arXiv, Reddit, packages,
    optional Google Trends) for the top skills.

    Each source is fetched concurrently and cached for 6-48h. Failed sources
    are omitted, never blocking the others. Empty when no scans have run.
    """
    from services.external_signals.aggregator import fetch_all_for_skills

    # Pick top skills from the most recent completed scan
    last_scan_q = await db.execute(
        select(Scan).where(Scan.status == "completed")
        .order_by(desc(Scan.triggered_at)).limit(1)
    )
    last_scan = last_scan_q.scalar_one_or_none()
    if last_scan is None:
        return InterestVsHiringResponse(
            skills=[], hiring_timeline=[], interest_signals=[],
            sources_enabled=[],
            note="No completed scans yet — run a scan to populate signals.",
        )

    skill_q = await db.execute(
        select(Skill).where(Skill.scan_id == last_scan.id)
        .order_by(desc(Skill.frequency_pct)).limit(top_skills)
    )
    skills = [s.canonical_name for s in skill_q.scalars().all()]

    # Resolve user domain from the resume profile if any (for Reddit subreddit
    # selection); fall back to "general".
    from models.resume import Resume
    from services.domain_classifier import classify_domain
    resume_q = await db.execute(
        select(Resume).where(Resume.parsed_profile_json.isnot(None))
        .order_by(desc(Resume.parsed_at)).limit(1)
    )
    resume = resume_q.scalar_one_or_none()
    user_domain = "general"
    if resume:
        try:
            profile = json.loads(resume.parsed_profile_json)
            user_domain, _ = classify_domain(
                skills=profile.get("skills", []), title=profile.get("title", ""),
            )
        except Exception:
            pass

    # Fan out to all enabled external sources
    aggregated = await fetch_all_for_skills(skills, domain=user_domain, weeks=weeks)

    # Build flat interest_signals list
    interest_signals: list[InterestSignal] = []
    sources_seen: set[str] = set()
    for skill_block in aggregated:
        skill = skill_block["skill"]
        for source_name, payload in (skill_block.get("sources") or {}).items():
            if not isinstance(payload, dict):
                continue
            sources_seen.add(source_name)
            counts_field = (
                payload.get("counts")
                or payload.get("scores")
                or []
            )
            extras = {
                k: v for k, v in payload.items()
                if k not in ("skill", "source", "weeks", "counts", "scores", "total")
            }
            interest_signals.append(InterestSignal(
                skill=skill,
                source=source_name,
                weeks=payload.get("weeks", []) or [],
                counts=[float(c) for c in counts_field],
                total=int(payload.get("total", 0) or 0),
                extras=extras or None,
            ))

    # Pull hiring timeline points for the same skills (≤weeks window)
    import datetime
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(weeks=weeks)
    hiring_timeline: list[dict] = []
    if skills:
        hiring_q = await db.execute(
            select(
                SkillObservation.canonical_name,
                SkillObservation.posted_at_week,
                func.count(SkillObservation.id),
            )
            .where(
                SkillObservation.canonical_name.in_(skills),
                SkillObservation.posted_at_week >= cutoff,
            )
            .group_by(
                SkillObservation.canonical_name,
                SkillObservation.posted_at_week,
            )
        )
        for canon, week, count in hiring_q.fetchall():
            hiring_timeline.append({
                "skill": canon,
                "week": week.date().isoformat(),
                "job_count": count,
            })

    return InterestVsHiringResponse(
        skills=skills,
        hiring_timeline=hiring_timeline,
        interest_signals=interest_signals,
        sources_enabled=sorted(sources_seen),
        note=None if interest_signals else "All external sources returned empty.",
    )
