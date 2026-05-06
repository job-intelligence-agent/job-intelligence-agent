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
    sources_json = Column(Text, nullable=True)
    cursor = Column(Integer, default=0)
    source_progress_json = Column(Text, nullable=True)  # {source: {done, total, status}}
    total_jobs_processed = Column(Integer, default=0)
    tokens_estimated = Column(Integer, nullable=True)
    tokens_actual = Column(Integer, nullable=True)
    cost_usd_actual = Column(Float, nullable=True)
    resume_id = Column(Integer, ForeignKey("resumes.id"), nullable=True)
