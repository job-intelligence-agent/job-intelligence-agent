from sqlalchemy import Column, Integer, String, Text, DateTime
from sqlalchemy.orm import DeclarativeBase
import datetime


class Base(DeclarativeBase):
    pass


class Resume(Base):
    __tablename__ = "resumes"

    id = Column(Integer, primary_key=True)
    uploaded_at = Column(DateTime, default=datetime.datetime.utcnow)
    file_hash = Column(String(64), unique=True, nullable=False)
    raw_text_local_only = Column(Text, nullable=False)  # never sent to LLM with PII
    parsed_profile_json = Column(Text, nullable=True)   # PII-stripped, cached LLM output
    model_name = Column(String(128), nullable=True)
    prompt_version_hash = Column(String(64), nullable=True)
    parsed_at = Column(DateTime, nullable=True)
