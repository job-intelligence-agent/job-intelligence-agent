from sqlalchemy import Column, Integer, String, Text, DateTime, Float, ForeignKey
from database import Base
import datetime


class Scan(Base):
    __tablename__ = "scans"

    id = Column(Integer, primary_key=True)
    triggered_at = Column(DateTime, default=datetime.datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)
    status = Column(String(32), default="pending", nullable=False)
    tier = Column(Integer, nullable=False)
    role_target = Column(String(256), nullable=True)
    role_target_source = Column(String(32), nullable=True)  # current_background | user_specified | agent_suggested
    sources_json = Column(Text, nullable=True)
    cursor = Column(Integer, default=0)
    source_progress_json = Column(Text, nullable=True)  # {source: {done, total, status}}
    total_jobs_processed = Column(Integer, default=0)
    tokens_estimated = Column(Integer, nullable=True)
    tokens_actual = Column(Integer, nullable=True)
    cost_usd_estimated = Column(Float, nullable=True)
    cost_usd_actual = Column(Float, nullable=True)
    last_checkpoint_at = Column(DateTime, nullable=True)
    # Per-stage cursors — index of last successfully-processed item within
    # that stage. Lets the SSE progress feed show "NLP: 47/100 jobs" instead
    # of a frozen percentage, and (in future) lets pipeline resume mid-stage.
    nlp_cursor = Column(Integer, nullable=True)
    displacement_cursor = Column(Integer, nullable=True)
    # Human-readable string written at every meaningful pipeline transition.
    # Surfaced verbatim by the SSE stream so the user sees current activity.
    current_operation = Column(String(512), nullable=True)
    error_message = Column(Text, nullable=True)
    resume_id = Column(Integer, ForeignKey("resumes.id"), nullable=True)
    # Cumulative scan: when set, this scan was built on top of `base_scan_id`,
    # only fetching jobs newer than the base scan's completed_at. Results
    # endpoints union jobs from both scans so the user sees the combined set.
    base_scan_id = Column(Integer, nullable=True)
