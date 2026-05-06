from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime


class ResumeProfile(BaseModel):
    title: Optional[str]
    skills: List[str] = []
    years_experience: Optional[int]
    education: Optional[str]
    companies: List[str] = []


class ScanEstimateResponse(BaseModel):
    tier: int
    tokens_estimated: int
    cost_usd_estimated: float
    time_minutes_estimated: float


class ScanStartRequest(BaseModel):
    tier: int  # 20, 50, or 100
    role_target: Optional[str] = None
    sources: List[str] = ["greenhouse", "lever", "indeed", "naukri", "workday"]


class ScanStatusResponse(BaseModel):
    scan_id: int
    status: str
    cursor: int
    total_jobs_processed: int
    cost_usd_actual: Optional[float]


class SkillResult(BaseModel):
    canonical_name: str
    frequency_pct: float
    hard_req_pct: float
    nice_to_have_pct: float
    irreplaceability_score: Optional[float]
    quadrant: Optional[str]
    half_life_months: Optional[float]


class JobCard(BaseModel):
    id: int
    title: str
    company: str
    location: Optional[str]
    seniority: Optional[str]
    salary_min: Optional[float]
    salary_max: Optional[float]
    apply_url: Optional[str]
    posted_at: Optional[datetime]
    match_score: Optional[float]
