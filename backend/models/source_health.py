from sqlalchemy import Column, Integer, String, DateTime, Text
from database import Base
import datetime


class SourceHealth(Base):
    """
    Per-source operational health record. One row per scraper source
    (greenhouse, lever, indeed, glassdoor, ziprecruiter, google, linkedin,
    linkedin_jobspy, naukri, workday). Updated on every fetch attempt so
    silent failures become visible on the Admin dashboard.
    """
    __tablename__ = "source_health"

    id = Column(Integer, primary_key=True)
    source = Column(String(64), nullable=False, index=True, unique=True)
    last_checked = Column(
        DateTime, default=datetime.datetime.utcnow, nullable=False
    )
    status = Column(String(16), nullable=False, default="unknown")  # healthy | degraded | failed | unknown
    jobs_returned = Column(Integer, nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    error_message = Column(Text, nullable=True)
    consecutive_failures = Column(Integer, nullable=False, default=0)
