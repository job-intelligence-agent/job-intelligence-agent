from sqlalchemy import Column, Integer, String, Text, DateTime, Index
from database import Base
import datetime


class LLMCache(Base):
    __tablename__ = "llm_cache"

    id = Column(Integer, primary_key=True)
    cache_key = Column(String(64), nullable=False, unique=True, index=True)
    model_name = Column(String(128), nullable=False)
    prompt_version_hash = Column(String(64), nullable=False)
    value_json = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=True)  # None = permanent
