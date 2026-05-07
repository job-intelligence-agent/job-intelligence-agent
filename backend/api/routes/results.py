import json
import datetime
from typing import List, Optional
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from database import get_db
from models.job import Job
from models.skill import Skill, SkillHistory
from models.scan import Scan
from models.resume import Resume
from api.schemas import (
    JobCard, JobsResponse, SkillResult, CoOccurrence,
    GapAnalysisResponse, StrengthItem, GapItem,
    DisplacementPageData, SkillDisplacement, ClusterUrgency, TimelineEvent,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Jobs — paginated
# ---------------------------------------------------------------------------

@router.get("/{scan_id}/jobs", response_model=JobsResponse)
async def get_jobs(
    scan_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    seniority: Optional[str] = None,
    source: Optional[str] = None,
    is_remote: Optional[bool] = None,
    min_match_score: Optional[float] = None,
    include_adjacent: bool = Query(True, description="include domain-adjacent roles (default True)"),
    sort_by: Optional[str] = Query(None, description="match|recency|salary"),
    db: AsyncSession = Depends(get_db),
):
    """Paginated job cards for a scan, optionally filtered by seniority or match score."""
    scan = await _require_scan(db, scan_id)

    from sqlalchemy import desc as _desc, or_
    # Cumulative scans union jobs from this scan AND its base scan so the
    # user sees the combined dataset built up across runs.
    scan_ids = [scan_id]
    if getattr(scan, "base_scan_id", None):
        scan_ids.append(scan.base_scan_id)
    base = select(Job).where(Job.scan_id.in_(scan_ids))
    if seniority:
        base = base.where(Job.seniority == seniority)
    if source:
        base = base.where(Job.source == source)
    if is_remote is not None:
        base = base.where(Job.is_remote == is_remote)
    if min_match_score is not None:
        base = base.where(Job.match_score >= min_match_score)
    if not include_adjacent:
        base = base.where(Job.is_adjacent == False)  # noqa: E712 - SQLAlchemy
    if sort_by == "match":
        base = base.order_by(_desc(Job.match_score))
    elif sort_by == "salary":
        base = base.order_by(_desc(Job.salary_max))
    else:
        base = base.order_by(_desc(Job.scraped_at))

    result = await db.execute(base.offset((page - 1) * page_size).limit(page_size))
    jobs = result.scalars().all()

    count_result = await db.execute(
        select(func.count(Job.id)).where(Job.scan_id.in_(scan_ids))
    )
    total = count_result.scalar_one()

    cards = []
    for j in jobs:
        card = JobCard(
            id=j.id,
            title=j.title,
            company=j.company,
            location=j.location,
            seniority=j.seniority,
            salary_min=j.salary_min,
            salary_max=j.salary_max,
            salary_currency=j.salary_currency,
            apply_url=j.apply_url,
            posted_at=j.posted_at,
            source=j.source,
            match_score=j.match_score,
            is_stale=bool(j.is_stale),
            first_seen_at=j.first_seen_at,
            is_adjacent=bool(j.is_adjacent),
            domain_confidence=j.domain_confidence,
        )
        cards.append(card)

    return JobsResponse(
        scan_id=scan_id,
        total=total,
        page=page,
        page_size=page_size,
        jobs=cards,
    )


# ---------------------------------------------------------------------------
# Frequency
# ---------------------------------------------------------------------------

@router.get("/{scan_id}/frequency", response_model=List[SkillResult])
async def get_frequency(
    scan_id: int,
    min_frequency_pct: float = Query(0.0, ge=0.0, le=100.0),
    db: AsyncSession = Depends(get_db),
):
    """Skill frequency table for a scan, sorted by frequency descending."""
    await _require_scan(db, scan_id)

    result = await db.execute(
        select(Skill)
        .where(Skill.scan_id == scan_id)
        .order_by(Skill.frequency_pct.desc())
    )
    skills = result.scalars().all()

    out = []
    for s in skills:
        freq = s.frequency_pct or 0.0
        if freq < min_frequency_pct:
            continue

        raw_variants = []
        if s.raw_variants_json:
            try:
                raw_variants = json.loads(s.raw_variants_json)
            except Exception:
                pass

        co_occurrences = []
        if s.co_occurrences_json:
            try:
                raw_co = json.loads(s.co_occurrences_json)
                co_occurrences = [CoOccurrence(**c) for c in raw_co if isinstance(c, dict)]
            except Exception:
                pass

        out.append(SkillResult(
            canonical_name=s.canonical_name,
            frequency_pct=freq,
            hard_req_pct=s.hard_req_pct or 0.0,
            nice_to_have_pct=s.nice_to_have_pct or 0.0,
            raw_variants=raw_variants,
            co_occurrences=co_occurrences,
            job_count=0,
            irreplaceability_score=s.irreplaceability_score,
            ai_risk_score=s.ai_risk_score,
            quadrant=s.quadrant,
            half_life_months=s.half_life_months,
        ))

    return out


# ---------------------------------------------------------------------------
# Displacement — full intelligence page data
# ---------------------------------------------------------------------------

@router.get("/{scan_id}/displacement", response_model=DisplacementPageData)
async def get_displacement(
    scan_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Full AI displacement intelligence for the page — skills, clusters, timeline, resilience."""
    scan = await _require_scan(db, scan_id)

    # Load all skills for this scan
    result = await db.execute(
        select(Skill)
        .where(Skill.scan_id == scan_id, Skill.irreplaceability_score.isnot(None))
        .order_by(Skill.frequency_pct.desc())
    )
    skills = result.scalars().all()

    # Load resume for user_has_skill computation
    resume_profile = await _load_latest_resume(db)
    resume_skill_set = _build_resume_skill_set(resume_profile)

    # Load skill history for sparklines + timeline events
    history_result = await db.execute(
        select(SkillHistory).order_by(SkillHistory.recorded_at.asc())
    )
    all_history = history_result.scalars().all()

    # Group history by skill name
    history_by_skill: dict[str, list[dict]] = {}
    for h in all_history:
        history_by_skill.setdefault(h.canonical_name, []).append({
            "recorded_at": h.recorded_at.isoformat() if h.recorded_at else None,
            "ai_risk_score": None,  # not stored in history — only frequency
            "frequency_pct": h.frequency_pct,
        })

    # Count total scans for context
    scan_count_result = await db.execute(
        select(func.count(Scan.id)).where(Scan.status == "completed")
    )
    scan_count = scan_count_result.scalar_one() or 1

    # Build SkillDisplacement list
    skill_list: list[SkillDisplacement] = []
    for s in skills:
        co_occs = []
        if s.co_occurrences_json:
            try:
                raw_co = json.loads(s.co_occurrences_json)
                co_occs = [{"skill": c.get("skill",""), "pct": c.get("count", 0)}
                           for c in raw_co if isinstance(c, dict)][:8]
            except Exception:
                pass

        user_has = _user_has_skill(s.canonical_name, resume_skill_set)
        skill_history = history_by_skill.get(s.canonical_name, [])

        # Confidence band: ±10 for leverage/endangered (volatile), ±5 for stable zones
        traj = s.ai_risk_trajectory or "stable"
        risk = s.ai_risk_score or 50
        conf_spread = 10 if traj in ("accelerating", "declining") else 5
        confidence_low = max(0, risk - conf_spread)
        confidence_high = min(100, risk + conf_spread)

        skill_list.append(SkillDisplacement(
            canonical_name=s.canonical_name,
            frequency_pct=s.frequency_pct or 0.0,
            hard_req_pct=s.hard_req_pct or 0.0,
            ai_risk_score=risk,
            ai_risk_trajectory=traj,
            quadrant=s.quadrant or "commoditized",
            irreplaceability_score=s.irreplaceability_score or 50,
            urgency_score=s.urgency_score or 5.0,
            half_life_months=s.half_life_months,
            bridge_recommendation=s.bridge_recommendation or "",
            co_occurrences=co_occs,
            user_has_skill=user_has,
            cluster_id=s.cluster_id or "cluster_0_other",
            ai_tasks_pct=s.ai_tasks_pct or 50,
            confidence_low=confidence_low,
            confidence_high=confidence_high,
            score_confidence=s.confidence,
            history=skill_history,
            displacement_scored_at=s.displacement_scored_at.isoformat() if s.displacement_scored_at else None,
        ))

    # Build cluster urgency aggregates
    clusters = _build_clusters(skill_list)

    # Build timeline events
    timeline_events = _build_timeline_events(skill_list, scan, scan_count)

    # Resume drift score
    drift_score = None
    if scan.source_progress_json:
        try:
            progress = json.loads(scan.source_progress_json)
            drift_score = progress.get("drift_score")
        except Exception:
            pass

    # Career resilience score (0-100): weighted average of future-proofness for skills user HAS
    resilience_score = _compute_resilience_score(skill_list)

    # One-move recommendation: best leverage-zone skill user lacks
    one_move = _compute_one_move(skill_list)

    return DisplacementPageData(
        scan_id=scan_id,
        role_target=scan.role_target or "",
        total_skills=len(skill_list),
        skills=skill_list,
        clusters=clusters,
        timeline_events=timeline_events,
        resume_drift_score=drift_score,
        scan_count=scan_count,
        career_resilience_score=resilience_score,
        one_move_recommendation=one_move,
    )


# ---------------------------------------------------------------------------
# Displacement helpers
# ---------------------------------------------------------------------------

def _build_resume_skill_set(resume_profile: Optional[dict]) -> set[str]:
    if not resume_profile:
        return set()
    return {s.lower().strip() for s in resume_profile.get("skills", [])}


def _user_has_skill(canonical: str, resume_skills: set[str]) -> bool:
    if not resume_skills:
        return False
    cl = canonical.lower().strip()
    if cl in resume_skills:
        return True
    # Partial match: resume has "aws" and canonical is "aws s3" etc.
    return any(cl in rs or rs in cl for rs in resume_skills)


def _build_clusters(skills: list[SkillDisplacement]) -> list[ClusterUrgency]:
    from collections import defaultdict
    clusters: dict[str, list[SkillDisplacement]] = defaultdict(list)
    for s in skills:
        clusters[s.cluster_id].append(s)

    result = []
    for cluster_id, cluster_skills in clusters.items():
        avg_urgency = sum(s.urgency_score for s in cluster_skills) / len(cluster_skills)

        # Project urgency forward using trajectory
        def projected_urgency(months: int) -> float:
            proj = avg_urgency
            for s in cluster_skills:
                if s.ai_risk_trajectory == "accelerating":
                    proj += (months / 6) * 0.5
                elif s.ai_risk_trajectory == "declining" and s.quadrant in ("endangered", "commoditized"):
                    proj += (months / 6) * 0.3
            return round(min(10.0, proj / len(cluster_skills) if len(cluster_skills) > 0 else proj), 1)

        # Infer readable cluster name from cluster_id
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

    return sorted(result, key=lambda c: c.urgency_now, reverse=True)


def _build_timeline_events(
    skills: list[SkillDisplacement],
    scan: Scan,
    scan_count: int,
) -> list[TimelineEvent]:
    events: list[TimelineEvent] = []
    now_str = datetime.datetime.utcnow().isoformat()

    # Today's events: current quadrant assignments
    for s in sorted(skills, key=lambda x: x.urgency_score, reverse=True)[:10]:
        zone_label = s.quadrant.replace("_", " ").title()
        events.append(TimelineEvent(
            event_type="zone_change",
            skill_name=s.canonical_name,
            zone=s.quadrant,
            description=f"{s.canonical_name} is in the {zone_label} zone — {s.bridge_recommendation[:80] if s.bridge_recommendation else 'see bridge strategy'}",
            timestamp=now_str,
            is_projected=False,
            urgency=s.urgency_score,
        ))

    # Projected events for skills with accelerating or declining trajectory
    for s in skills:
        if s.ai_risk_trajectory == "accelerating" and s.quadrant == "leverage":
            months = max(6, int(s.half_life_months or 24) // 2)
            proj_date = (datetime.datetime.utcnow() + datetime.timedelta(days=months * 30)).strftime("%b %Y")
            events.append(TimelineEvent(
                event_type="threshold_crossed",
                skill_name=s.canonical_name,
                zone="endangered",
                description=f"{s.canonical_name} projected to cross the AI risk threshold — demand is accelerating toward automation by ~{proj_date}",
                timestamp=(datetime.datetime.utcnow() + datetime.timedelta(days=months * 30)).isoformat(),
                is_projected=True,
                urgency=min(10.0, s.urgency_score + 1.5),
            ))
        elif s.ai_risk_trajectory == "declining" and s.quadrant in ("leverage", "future_proof"):
            months = int(s.half_life_months or 48)
            proj_date = (datetime.datetime.utcnow() + datetime.timedelta(days=months * 30)).strftime("%b %Y")
            events.append(TimelineEvent(
                event_type="zone_change",
                skill_name=s.canonical_name,
                zone="commoditized",
                description=f"{s.canonical_name} projected to commoditize by ~{proj_date} — demand declining as AI absorbs routine use cases",
                timestamp=(datetime.datetime.utcnow() + datetime.timedelta(days=months * 30)).isoformat(),
                is_projected=True,
                urgency=s.urgency_score,
            ))

        # Apply window for high-urgency future_proof skills user lacks
        if not s.user_has_skill and s.quadrant == "future_proof" and s.urgency_score >= 6:
            events.append(TimelineEvent(
                event_type="apply_window",
                skill_name=s.canonical_name,
                zone="future_proof",
                description=f"Apply window open for {s.canonical_name} — appears in {s.frequency_pct:.0f}% of jobs and AI risk is low. Best time to acquire is now.",
                timestamp=(datetime.datetime.utcnow() + datetime.timedelta(days=90)).isoformat(),
                is_projected=True,
                urgency=s.urgency_score,
            ))

    # Sort: most urgent projected first, then today events
    events.sort(key=lambda e: (not e.is_projected, -e.urgency))
    return events[:30]


def _compute_resilience_score(skills: list[SkillDisplacement]) -> Optional[float]:
    """Weighted career resilience score for skills user HAS."""
    owned = [s for s in skills if s.user_has_skill]
    if not owned:
        return None
    total_weight = sum(s.frequency_pct for s in owned)
    if total_weight == 0:
        return None
    weighted_sum = sum(
        ((s.irreplaceability_score - s.ai_risk_score + 100) / 2) * s.frequency_pct
        for s in owned
    )
    raw = weighted_sum / total_weight
    return round(max(0, min(100, raw)), 1)


def _compute_one_move(skills: list[SkillDisplacement]) -> Optional[str]:
    """
    Identify the single highest-leverage skill to add.
    Priority: future_proof > leverage, high frequency, user does NOT have.
    """
    candidates = [
        s for s in skills
        if not s.user_has_skill and s.quadrant in ("future_proof", "leverage")
        and s.frequency_pct >= 10
    ]
    if not candidates:
        candidates = [s for s in skills if not s.user_has_skill and s.frequency_pct >= 5]
    if not candidates:
        return None

    # Score: future_proof gets bonus, then frequency, then lower ai_risk
    def score(s: SkillDisplacement) -> float:
        quad_bonus = 20 if s.quadrant == "future_proof" else 10 if s.quadrant == "leverage" else 0
        return quad_bonus + s.frequency_pct - (s.ai_risk_score * 0.3)

    best = max(candidates, key=score)
    zone_label = best.quadrant.replace("_", " ")
    return (
        f"{best.canonical_name} — appears in {best.frequency_pct:.0f}% of target roles, "
        f"sits in the {zone_label} zone with {best.irreplaceability_score:.0f}/100 irreplaceability. "
        f"{best.bridge_recommendation[:120] if best.bridge_recommendation else ''}"
    )


async def _load_latest_resume(db: AsyncSession) -> Optional[dict]:
    result = await db.execute(
        select(Resume)
        .where(Resume.parsed_profile_json.isnot(None))
        .order_by(Resume.parsed_at.desc())
        .limit(1)
    )
    resume = result.scalar_one_or_none()
    if not resume:
        return None
    try:
        return json.loads(resume.parsed_profile_json)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Gap analysis
# ---------------------------------------------------------------------------

@router.get("/{scan_id}/gaps", response_model=GapAnalysisResponse)
async def get_gaps(
    scan_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Gap analysis result for a scan (generated by gap_agent during pipeline)."""
    scan = await _require_scan(db, scan_id)

    # Gap analysis is stored in scan metadata or can be reconstructed
    # For now surface what was stored in source_progress_json under 'gap_analysis' key
    gap_data: dict = {}
    if scan.source_progress_json:
        try:
            progress = json.loads(scan.source_progress_json)
            gap_data = progress.get("gap_analysis", {})
        except Exception:
            pass

    if not gap_data:
        # Return empty structure — gap analysis may not have run yet
        return GapAnalysisResponse(
            scan_id=scan_id,
            resume_alignment_pct=0.0,
        )

    strengths = [StrengthItem(**s) for s in gap_data.get("strengths", []) if isinstance(s, dict)]
    gaps = [GapItem(**g) for g in gap_data.get("gaps", []) if isinstance(g, dict)]

    return GapAnalysisResponse(
        scan_id=scan_id,
        resume_alignment_pct=gap_data.get("resume_alignment_pct", 0.0),
        strengths=strengths,
        gaps=gaps,
        priority_learning_path=gap_data.get("priority_learning_path", []),
    )


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

async def _require_scan(db: AsyncSession, scan_id: int) -> Scan:
    result = await db.execute(select(Scan).where(Scan.id == scan_id))
    scan = result.scalar_one_or_none()
    if not scan:
        raise HTTPException(status_code=404, detail=f"Scan {scan_id} not found.")
    return scan
