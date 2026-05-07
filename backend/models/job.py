from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean, Float, ForeignKey
from database import Base
import datetime


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True)
    scan_id = Column(Integer, ForeignKey("scans.id"), nullable=True, index=True)
    source = Column(String(64), nullable=False)
    external_id = Column(String(256), nullable=True)
    title = Column(String(256), nullable=False)
    company = Column(String(256), nullable=False)
    location = Column(String(256), nullable=True)
    seniority = Column(String(32), nullable=True)
    description_hash = Column(String(64), nullable=False, index=True)
    posted_at = Column(DateTime, nullable=True)
    scraped_at = Column(DateTime, default=datetime.datetime.utcnow)
    apply_url = Column(Text, nullable=True)
    raw_description_local = Column(Text, nullable=False)
    parsed_requirements_json = Column(Text, nullable=True)
    salary_min = Column(Float, nullable=True)
    salary_max = Column(Float, nullable=True)
    salary_currency = Column(String(8), nullable=True)
    is_duplicate = Column(Boolean, default=False)
    is_remote = Column(Boolean, nullable=True)
    is_stale = Column(Boolean, default=False)
    match_score = Column(Float, nullable=True)
