from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean
from database import Base
import datetime


class Resume(Base):
    __tablename__ = "resumes"

    id = Column(Integer, primary_key=True)
    uploaded_at = Column(DateTime, default=datetime.datetime.utcnow)
    file_hash = Column(String(64), unique=True, nullable=False)
    file_type = Column(String(16), nullable=True)
    raw_text_local_only = Column(Text, nullable=False)
    parsed_profile_json = Column(Text, nullable=True)
    model_name = Column(String(128), nullable=True)
    prompt_version_hash = Column(String(64), nullable=True)
    parsed_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True)
