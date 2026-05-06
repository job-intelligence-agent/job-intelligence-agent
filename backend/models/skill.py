from sqlalchemy import Column, Integer, String, Float, Text, DateTime, ForeignKey
import datetime
from .resume import Base


class Skill(Base):
    __tablename__ = "skills"

    id = Column(Integer, primary_key=True)
    scan_id = Column(Integer, ForeignKey("scans.id"), nullable=False)
    canonical_name = Column(String(256), nullable=False)
    raw_variants_json = Column(Text, nullable=True)
    frequency_pct = Column(Float, nullable=True)
    hard_req_pct = Column(Float, nullable=True)
    nice_to_have_pct = Column(Float, nullable=True)
    co_occurrences_json = Column(Text, nullable=True)
    irreplaceability_score = Column(Float, nullable=True)
    ai_risk_score = Column(Float, nullable=True)
    half_life_months = Column(Float, nullable=True)
    quadrant = Column(String(32), nullable=True)  # commoditized/endangered/leverage/future_proof
    displacement_model_name = Column(String(128), nullable=True)
    displacement_prompt_hash = Column(String(64), nullable=True)
    displacement_scored_at = Column(DateTime, nullable=True)


class SkillHistory(Base):
    __tablename__ = "skill_history"

    id = Column(Integer, primary_key=True)
    scan_id = Column(Integer, ForeignKey("scans.id"), nullable=False)
    canonical_name = Column(String(256), nullable=False)
    frequency_pct = Column(Float, nullable=False)
    recorded_at = Column(DateTime, default=datetime.datetime.utcnow)
