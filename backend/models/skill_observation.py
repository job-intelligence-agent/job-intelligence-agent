from sqlalchemy import Column, Integer, String, DateTime, Index
from database import Base


class SkillObservation(Base):
    """
    One row per (skill, job) mention, persisted across all scans.

    Powers the real hiring timeline: we group by `posted_at_week` to compute
    actual weekly frequencies for any skill, instead of interpolating fake
    history from a 2-point velocity diff. Every NLP run appends one row
    per matched skill per job.

    De-duplicated by `(canonical_name, job_external_id)` — re-scans of the
    same listing don't double-count.
    """
    __tablename__ = "skill_observations"

    id = Column(Integer, primary_key=True)
    canonical_name = Column(String(256), nullable=False, index=True)
    # ISO week start (Monday 00:00 UTC) for grouping. Stored as DateTime so
    # date-range queries stay fast across many years of accumulated data.
    posted_at_week = Column(DateTime, nullable=False, index=True)
    # The job this observation came from. Soft pointer — no FK because jobs
    # may be deleted/aged out while observations remain useful for trend.
    job_external_id = Column(String(256), nullable=True)
    job_company = Column(String(256), nullable=True)
    job_source = Column(String(64), nullable=True)
    scan_id = Column(Integer, nullable=False, index=True)
    observed_at = Column(DateTime, nullable=False)

    __table_args__ = (
        # Composite index for the hiring-timeline query path:
        # GROUP BY posted_at_week WHERE canonical_name = ?
        Index("ix_skill_obs_canon_week", "canonical_name", "posted_at_week"),
    )
