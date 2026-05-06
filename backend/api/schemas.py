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


class ScanStartRequest(BaseModel):
    tier: int = Field(..., ge=1, description="Number of jobs to scan (e.g. 20, 50, 100)")
    role_target: Optional[str] = None
    sources: List[str] = ["greenhouse", "lever", "indeed", "naukri", "workday"]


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
