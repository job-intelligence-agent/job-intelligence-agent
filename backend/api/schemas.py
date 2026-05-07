from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime


# ---------------------------------------------------------------------------
# Resume
# ---------------------------------------------------------------------------

class ResumeProfile(BaseModel):
    title: Optional[str] = None
    skills: List[str] = []
    years_experience: Optional[int] = None
    education: Optional[str] = None
    companies: List[str] = []
    certifications: List[str] = []


class ResumeUploadResponse(BaseModel):
    status: str
    profile: ResumeProfile
    agent: str
    total_tokens: int
    total_cost_usd: float


# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------

class ScanEstimateResponse(BaseModel):
    tier: int
    tokens_estimated: int
    cost_usd_estimated: float
    time_minutes_estimated: float
    within_cap: bool
    cap_usd: float
    model: str
    breakdown: dict
    # Calibration (Improvement 10) — computed from actual vs estimated ratios
    # of recent completed scans. UI uses these to render a confidence band.
    calibration_multiplier: float = 1.0
    calibration_sample_size: int = 0
    calibration_confidence: str = "low"
    calibration_note: str = ""


class ScanStartRequest(BaseModel):
    tier: int = Field(..., ge=1, description="Number of jobs to scan (e.g. 20, 50, 100)")
    role_target: Optional[str] = None
    role_target_source: Optional[str] = "current_background"  # current_background | user_specified | agent_suggested
    sources: List[str] = [
        "greenhouse", "lever",          # ATS boards
        "linkedin", "linkedin_jobspy",  # LinkedIn: guest API + JobSpy
        "indeed", "glassdoor",          # JobSpy-backed
        "ziprecruiter", "google",       # JobSpy-backed
        "naukri",                       # India market
    ]


class ScanStartResponse(BaseModel):
    scan_id: int
    status: str


class ScanStatusResponse(BaseModel):
    scan_id: int
    status: str
    cursor: int
    total_jobs_processed: int
    cost_usd_actual: Optional[float] = None
    tokens_actual: Optional[int] = None
    triggered_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    source_progress: Optional[dict] = None
    # Cumulative scan metadata (Improvement 3): when set, this scan layered on
    # top of `base_scan_id`, only fetching jobs newer than its completion.
    # Frontend uses this to show "Building on your scan from N minutes ago".
    base_scan_id: Optional[int] = None
    base_completed_at: Optional[datetime] = None
    # Per-stage cursors and human-readable operation message (Improvement 4 + 5).
    nlp_cursor: Optional[int] = None
    displacement_cursor: Optional[int] = None
    current_operation: Optional[str] = None


class RateLimitStatus(BaseModel):
    active_scans: int
    cooldown_remaining_seconds: int
    can_start_scan: bool


# ---------------------------------------------------------------------------
# Skill / Frequency
# ---------------------------------------------------------------------------

class CoOccurrence(BaseModel):
    skill: str
    count: int


class SkillResult(BaseModel):
    canonical_name: str
    frequency_pct: float
    hard_req_pct: float
    nice_to_have_pct: float
    raw_variants: List[str] = []
    co_occurrences: List[CoOccurrence] = []
    seniority_breakdown: dict = {}
    job_count: int = 0
    irreplaceability_score: Optional[float] = None
    ai_risk_score: Optional[float] = None
    quadrant: Optional[str] = None
    half_life_months: Optional[float] = None
    trajectory: Optional[str] = None
    bridge_recommendation: Optional[str] = None


# ---------------------------------------------------------------------------
# Jobs / Job cards
# ---------------------------------------------------------------------------

class JobCard(BaseModel):
    id: Optional[int] = None
    title: str
    company: str
    location: Optional[str] = None
    seniority: Optional[str] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_currency: Optional[str] = None
    apply_url: Optional[str] = None
    posted_at: Optional[datetime] = None
    source: Optional[str] = None
    match_score: Optional[float] = None
    matched_skills: List[str] = []
    missing_skills: List[str] = []
    is_stale: bool = False
    first_seen_at: Optional[datetime] = None
    is_adjacent: bool = False
    domain_confidence: Optional[float] = None


class JobsResponse(BaseModel):
    scan_id: int
    total: int
    page: int
    page_size: int
    jobs: List[JobCard]


# ---------------------------------------------------------------------------
# Gap analysis
# ---------------------------------------------------------------------------

class StrengthItem(BaseModel):
    canonical_name: str
    frequency_pct: float
    hard_req_pct: float
    quadrant: Optional[str] = None
    irreplaceability_score: Optional[float] = None


class GapItem(BaseModel):
    canonical_name: str
    frequency_pct: float
    hard_req_pct: float
    irreplaceability_score: Optional[float] = None
    quadrant: Optional[str] = None
    bridge_recommendation: str = ""
    learning_time_weeks: Optional[int] = None
    priority: Optional[str] = None


class GapAnalysisResponse(BaseModel):
    scan_id: int
    resume_alignment_pct: float
    strengths: List[StrengthItem] = []
    gaps: List[GapItem] = []
    priority_learning_path: List[str] = []


# ---------------------------------------------------------------------------
# Displacement Intelligence Page
# ---------------------------------------------------------------------------

class SkillDisplacement(BaseModel):
    canonical_name: str
    frequency_pct: float
    hard_req_pct: float
    ai_risk_score: float
    ai_risk_trajectory: str  # accelerating | stable | improving | plateauing | declining
    quadrant: str            # future_proof | leverage | endangered | commoditized
    irreplaceability_score: float
    urgency_score: float     # 1-10
    half_life_months: Optional[float] = None
    bridge_recommendation: str = ""
    co_occurrences: List[dict] = []
    user_has_skill: bool = False
    cluster_id: str = "cluster_0_other"
    ai_tasks_pct: float = 50.0
    confidence_low: float = 0.0
    confidence_high: float = 100.0
    # Reliability of this skill's score (Improvement 7 double-scoring):
    # 1.0 high, 0.66 medium, 0.33 low. UI shows an indicator when < 1.0.
    score_confidence: Optional[float] = None
    history: List[dict] = []
    displacement_scored_at: Optional[str] = None


class ClusterUrgency(BaseModel):
    cluster_id: str
    cluster_name: str
    skills: List[str] = []
    urgency_now: float
    # Future-horizon projections are nullable — we only emit them when we
    # have enough historical scans (≥3) to fit a real trend. Multiplying
    # `urgency_now` by 1.1 / 1.2 / 1.35 (the previous behaviour) was
    # invented data, not a forecast. Leaving these null until real history
    # is the honest signal.
    urgency_6m: Optional[float] = None
    urgency_12m: Optional[float] = None
    urgency_24m: Optional[float] = None


class InterestSignal(BaseModel):
    """One external-source signal for one skill, weekly buckets."""
    skill: str
    source: str           # "hackernews" | "github" | "stackoverflow" | "arxiv" | "reddit" | "packages" | "google_trends"
    weeks: List[str] = []
    counts: List[float] = []     # numeric series; varies by source semantics
    total: int = 0
    extras: Optional[dict] = None  # source-specific extras (e.g. npm/pypi pkg names)


class InterestVsHiringResponse(BaseModel):
    """Combined response: hiring + external interest signals for top skills."""
    skills: List[str]
    hiring_timeline: List[dict] = []     # parallel to skills, weekly hiring counts
    interest_signals: List[InterestSignal] = []
    sources_enabled: List[str] = []
    note: Optional[str] = None


class HiringTimelinePoint(BaseModel):
    """One bucketed weekly frequency for one skill, from real posted_at data."""
    week: str  # ISO date of Monday (e.g. "2026-04-22")
    canonical_name: str
    job_count: int          # absolute jobs mentioning skill in this week
    frequency_pct: float    # share of all jobs we observed in this week


class HiringTimelineResponse(BaseModel):
    weeks: List[str]                    # sorted ISO week starts
    skills: List[str]                   # canonical names included
    points: List[HiringTimelinePoint]   # flat list — frontend reshapes
    total_observations: int             # total rows considered
    note: Optional[str] = None          # honest caveat for sparse data


class TimelineEvent(BaseModel):
    event_type: str          # zone_change | threshold_crossed | score_change | drift_event | apply_window | projection
    skill_name: Optional[str] = None
    zone: Optional[str] = None
    description: str
    timestamp: str
    is_projected: bool = False
    urgency: float = 5.0


class DisplacementPageData(BaseModel):
    scan_id: int
    role_target: str
    total_skills: int
    skills: List[SkillDisplacement] = []
    clusters: List[ClusterUrgency] = []
    timeline_events: List[TimelineEvent] = []
    resume_drift_score: Optional[float] = None
    scan_count: int = 1
    career_resilience_score: Optional[float] = None
    one_move_recommendation: Optional[str] = None


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

class ScanSummary(BaseModel):
    id: int
    status: str
    tier: int
    role_target: Optional[str] = None
    triggered_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    total_jobs_processed: int
    cost_usd_actual: Optional[float] = None


class VelocitySignal(BaseModel):
    canonical_name: str
    current_pct: float
    prior_pct: float
    delta: float
    trend: str


class DriftRecord(BaseModel):
    scan_id: int
    drift_score: float
    recorded_at: Optional[datetime] = None
