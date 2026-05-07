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
    history: List[dict] = []
    displacement_scored_at: Optional[str] = None


class ClusterUrgency(BaseModel):
    cluster_id: str
    cluster_name: str
    skills: List[str] = []
    urgency_now: float
    urgency_6m: float
    urgency_12m: float
    urgency_24m: float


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
