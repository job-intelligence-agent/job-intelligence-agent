from sqlalchemy import Column, Integer, String, Float, Text, DateTime, ForeignKey
from database import Base
import datetime


class Skill(Base):
    __tablename__ = "skills"

    id = Column(Integer, primary_key=True)
    scan_id = Column(Integer, ForeignKey("scans.id"), nullable=False, index=True)
    canonical_name = Column(String(256), nullable=False)
    raw_variants_json = Column(Text, nullable=True)
    frequency_pct = Column(Float, nullable=True)
    hard_req_pct = Column(Float, nullable=True)
    nice_to_have_pct = Column(Float, nullable=True)
    co_occurrences_json = Column(Text, nullable=True)
    irreplaceability_score = Column(Float, nullable=True)
    ai_risk_score = Column(Float, nullable=True)
    half_life_months = Column(Float, nullable=True)
    quadrant = Column(String(32), nullable=True)
    displacement_model_name = Column(String(128), nullable=True)
    displacement_prompt_hash = Column(String(64), nullable=True)
    displacement_scored_at = Column(DateTime, nullable=True)
    displacement_expires_at = Column(DateTime, nullable=True)
    confidence = Column(Float, nullable=True)
    ai_risk_trajectory = Column(String(32), nullable=True)
    bridge_recommendation = Column(Text, nullable=True)
    displacement_model = Column(String(64), nullable=True)
    urgency_score = Column(Float, nullable=True)        # 1-10 composite urgency
    cluster_id = Column(String(64), nullable=True)     # co-occurrence cluster label
    ai_tasks_pct = Column(Float, nullable=True)        # % tasks AI can currently handle


class SkillHistory(Base):
    __tablename__ = "skill_history"

    id = Column(Integer, primary_key=True)
    scan_id = Column(Integer, ForeignKey("scans.id"), nullable=False, index=True)
    canonical_name = Column(String(256), nullable=False, index=True)
    frequency_pct = Column(Float, nullable=False)
    recorded_at = Column(DateTime, default=datetime.datetime.utcnow)
