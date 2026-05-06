"""
Report Agent — final output assembly (read-only, no new LLM calls).

Assembles all upstream agent outputs into the final structured report:
  - frequency: NLP skill frequency table (top N skills)
  - displacement: AI risk quadrant data per skill
  - gaps: gap analysis result from gap_agent
  - job_cards: per-job match scoring against resume canonicals
  - velocity_signals: skill demand trend vs prior scan (if SkillHistory available)
  - resume_drift_score: how far resume skills have drifted from market demand
  - uncertainty_flags: all low-confidence or missing-data warnings surfaced for UI

No LLM calls in this agent. No data modification.
"""
from datetime import datetime, timezone
from typing import Optional

from agents.base_agent import BaseAgent
from services.logger import get_logger, timed_operation


class ReportAgent(BaseAgent):
    agent_name = "report"

    def __init__(self):
        super().__init__()
        self.logger = get_logger("report")

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    async def run(
        self,
        scan_id: int,
        frequency_data: Optional[list[dict]] = None,
        displacement_data: Optional[list[dict]] = None,
        gap_data: Optional[dict] = None,
        jobs: Optional[list[dict]] = None,
        resume_profile: Optional[dict] = None,
        skill_history: Optional[list[dict]] = None,
    ) -> dict:
        """
        Assemble the final report. All inputs are optional — missing sections
        are surfaced as uncertainty_flags rather than causing a hard failure.

        Parameters:
          scan_id:          ID of the scan being reported on
          frequency_data:   list of NlpAgent output records
          displacement_data: list of DisplacementAgent output records
          gap_data:         GapAgent output dict
          jobs:             raw scraped jobs (for job card construction)
          resume_profile:   ResumeAgent output (for match scoring)
          skill_history:    prior SkillHistory DB records (for velocity signals)
        """
        self.preflight("assemble", {
            "frequency_data": frequency_data,
            "displacement_data": displacement_data,
            "gap_data": gap_data,
        })

        uncertainty_flags: list[str] = []

        with timed_operation(self.logger, "report", "assemble", scan_id=scan_id):
            # Collect uncertainty flags from missing inputs
            if not frequency_data:
                uncertainty_flags.append("frequency_data unavailable — NLP step may have failed")
            if not displacement_data:
                uncertainty_flags.append("displacement_data unavailable — displacement step may have failed")
            if not gap_data:
                uncertainty_flags.append("gap_data unavailable — gap analysis step may have failed")

            # Build displacement lookup for enrichment
            displacement_map: dict[str, dict] = {}
            if displacement_data:
                displacement_map = {d["canonical_name"]: d for d in displacement_data}

            # Job cards — per-job match scoring
            job_cards = []
            if jobs and resume_profile:
                resume_canonicals = set(resume_profile.get("skills", []))
                job_cards = _build_job_cards(jobs, resume_canonicals, displacement_map)
            elif jobs and not resume_profile:
                uncertainty_flags.append("No resume profile — job match scores unavailable")
                job_cards = [_basic_job_card(j) for j in jobs[:50]]

            # Velocity signals from SkillHistory
            velocity_signals = []
            if skill_history and frequency_data:
                velocity_signals = _compute_velocity_signals(frequency_data, skill_history)

            # Resume drift score
            resume_drift_score: Optional[float] = None
            if gap_data and resume_profile:
                resume_drift_score = _compute_drift_score(gap_data)

            report = {
                "scan_id": scan_id,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "frequency": frequency_data or [],
                "displacement": displacement_data or [],
                "gaps": gap_data or {},
                "job_cards": job_cards,
                "velocity_signals": velocity_signals,
                "resume_drift_score": resume_drift_score,
                "uncertainty_flags": uncertainty_flags,
            }

        self.validate(report)

        self.logger.info(
            "report_assembled",
            scan_id=scan_id,
            frequency_skills=len(report["frequency"]),
            displacement_skills=len(report["displacement"]),
            job_cards=len(report["job_cards"]),
            gaps=len(report.get("gaps", {}).get("gaps", [])),
            uncertainty_flags=len(uncertainty_flags),
        )
        return report


# ---------------------------------------------------------------------------
# Pure assembly helpers
# ---------------------------------------------------------------------------

def _build_job_cards(
    jobs: list[dict],
    resume_canonicals: set[str],
    displacement_map: dict[str, dict],
) -> list[dict]:
    """
    Build job cards with a match score: % of job's extracted skills
    that are present in the resume, weighted by irreplaceability.
    Sorted by match_score descending.
    """
    cards = []
    for job in jobs[:100]:  # cap at 100 cards
        job_skills_raw = job.get("parsed_requirements_json")
        if isinstance(job_skills_raw, str):
            import json
            try:
                job_skills = set(json.loads(job_skills_raw))
            except Exception:
                job_skills = set()
        elif isinstance(job_skills_raw, list):
            job_skills = set(job_skills_raw)
        else:
            job_skills = set()

        matched = resume_canonicals & job_skills
        match_score = round(len(matched) / len(job_skills) * 100, 1) if job_skills else 0.0

        # Weight by average irreplaceability of matched skills
        irrepl_scores = [
            displacement_map.get(s, {}).get("irreplaceability_score", 50)
            for s in matched
        ]
        weighted_score = match_score * (sum(irrepl_scores) / (len(irrepl_scores) * 100)) if irrepl_scores else match_score

        cards.append({
            "title": job.get("title", ""),
            "company": job.get("company", ""),
            "location": job.get("location"),
            "apply_url": job.get("apply_url", ""),
            "posted_at": job.get("posted_at"),
            "source": job.get("source", ""),
            "match_score": round(weighted_score, 1),
            "matched_skills": sorted(matched),
            "missing_skills": sorted(job_skills - resume_canonicals),
            "seniority": job.get("seniority", "mid"),
            "salary_min": job.get("salary_min"),
            "salary_max": job.get("salary_max"),
            "salary_currency": job.get("salary_currency"),
        })

    return sorted(cards, key=lambda x: x["match_score"], reverse=True)


def _basic_job_card(job: dict) -> dict:
    """Minimal job card when no resume is available for matching."""
    return {
        "title": job.get("title", ""),
        "company": job.get("company", ""),
        "location": job.get("location"),
        "apply_url": job.get("apply_url", ""),
        "posted_at": job.get("posted_at"),
        "source": job.get("source", ""),
        "match_score": None,
        "matched_skills": [],
        "missing_skills": [],
        "seniority": job.get("seniority", "mid"),
        "salary_min": job.get("salary_min"),
        "salary_max": job.get("salary_max"),
        "salary_currency": job.get("salary_currency"),
    }


def _compute_velocity_signals(
    current_freq: list[dict],
    history: list[dict],
) -> list[dict]:
    """
    Compare current frequency data against SkillHistory records.
    Returns list of {canonical_name, current_pct, prior_pct, delta, trend}.
    Trend: 'rising' | 'falling' | 'stable'.
    """
    history_map = {h.get("canonical_name"): h.get("frequency_pct", 0) for h in history}
    signals = []

    for rec in current_freq:
        cn = rec.get("canonical_name")
        if not cn or cn not in history_map:
            continue
        current_pct = rec.get("frequency_pct", 0)
        prior_pct = history_map[cn]
        delta = round(current_pct - prior_pct, 1)
        trend = "rising" if delta > 2 else "falling" if delta < -2 else "stable"
        signals.append({
            "canonical_name": cn,
            "current_pct": current_pct,
            "prior_pct": prior_pct,
            "delta": delta,
            "trend": trend,
        })

    return sorted(signals, key=lambda x: abs(x["delta"]), reverse=True)


def _compute_drift_score(gap_data: dict) -> float:
    """
    Drift score: how misaligned the resume is from the market.
    100 - alignment_pct, adjusted for high-priority gaps.
    Range 0–100 (100 = maximum drift).
    """
    alignment = gap_data.get("resume_alignment_pct", 50)
    critical_gaps = sum(
        1 for g in gap_data.get("gaps", [])
        if g.get("priority") == "critical"
    )
    # Each critical gap adds 5 points of drift, capped at 100
    raw_drift = (100 - alignment) + (critical_gaps * 5)
    return min(round(raw_drift, 1), 100.0)
