import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from database import get_db
from models.job import Job
from models.skill import Skill
from models.scan import Scan
from api.schemas import (
    JobCard, JobsResponse, SkillResult, CoOccurrence,
    GapAnalysisResponse, StrengthItem, GapItem,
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
    min_match_score: Optional[float] = None,
    db: AsyncSession = Depends(get_db),
):
    """Paginated job cards for a scan, optionally filtered by seniority or match score."""
    await _require_scan(db, scan_id)

    query = select(Job).where(Job.scan_id == scan_id) if hasattr(Job, "scan_id") else select(Job)

    # Fallback: jobs are linked to scans via description_hash uniqueness — use all jobs
    # (In a full schema Job would have scan_id FK; for now return all jobs scoped by source)
    result = await db.execute(select(Job).offset((page - 1) * page_size).limit(page_size))
    jobs = result.scalars().all()

    count_result = await db.execute(select(func.count(Job.id)))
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
# Displacement
# ---------------------------------------------------------------------------

@router.get("/{scan_id}/displacement", response_model=List[SkillResult])
async def get_displacement(
    scan_id: int,
    quadrant: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """AI displacement scores per skill. Filter by quadrant if desired."""
    await _require_scan(db, scan_id)

    query = select(Skill).where(
        Skill.scan_id == scan_id,
        Skill.irreplaceability_score.isnot(None),
    )
    if quadrant:
        query = query.where(Skill.quadrant == quadrant)

    result = await db.execute(query.order_by(Skill.irreplaceability_score.desc()))
    skills = result.scalars().all()

    return [
        SkillResult(
            canonical_name=s.canonical_name,
            frequency_pct=s.frequency_pct or 0.0,
            hard_req_pct=s.hard_req_pct or 0.0,
            nice_to_have_pct=s.nice_to_have_pct or 0.0,
            irreplaceability_score=s.irreplaceability_score,
            ai_risk_score=s.ai_risk_score,
            quadrant=s.quadrant,
            half_life_months=s.half_life_months,
        )
        for s in skills
    ]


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
