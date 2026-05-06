"""
Displacement Agent — AI risk scoring + quadrant placement per unique skill.

Scoring pipeline per skill:
  1. Cache check (30-day TTL, model + prompt version verified)
  2. Preflight (hard-stop if canonical_name missing; warn on cache hit)
  3. Structured LLM call → parse JSON → validate against skill contract
  4. Write result to cache
  5. Derive quadrant from irreplaceability_score + ai_risk_score matrix

Quadrant matrix:
  high irrepl + low AI risk  → future_proof
  high irrepl + high AI risk → leverage
  low irrepl  + high AI risk → endangered
  low irrepl  + low AI risk  → commoditized

Scores per skill only — never per job, never per resume.
"""
import hashlib
import json
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from agents.base_agent import BaseAgent, AgentError, ValidationError
from services import cache as cache_mod
from services.logger import get_logger, timed_operation
from config import settings

# Prompt version — bump when prompt wording changes to invalidate cache
_PROMPT_VERSION = "displacement_v1"
_PROMPT_HASH = hashlib.sha256(_PROMPT_VERSION.encode()).hexdigest()

_SYSTEM_PROMPT = """\
You are a labor market analyst specialising in AI's impact on technical skills.
You assess how AI tools and automation are reshaping demand for specific skills.
Respond with valid JSON only — no markdown fences, no prose outside the JSON object.\
"""

_USER_PROMPT_TEMPLATE = """\
Assess the AI displacement risk for the technical skill: "{skill}"

Context — this skill co-occurs most with: {cooccurrence_context}

Return a JSON object with exactly these fields:
{{
  "irreplaceability_score": <int 0-100, 100=humans still essential>,
  "ai_risk_score": <int 0-100, 100=AI can fully automate this skill>,
  "half_life_months": <int, estimated months until skill loses 50% market value due to AI>,
  "trajectory": <"stable"|"accelerating"|"plateauing">,
  "ai_tasks_pct": <int 0-100, % of tasks AI can currently handle>,
  "bridge_recommendation": <string, 1-2 sentences: what human capability sits above this skill that AI cannot reach>
}}

Rules:
- irreplaceability_score + ai_risk_score should roughly sum to 100 (± 20 allowed)
- bridge_recommendation must be specific to this skill, not generic advice
- If uncertain, lean toward trajectory="stable" and note uncertainty in bridge_recommendation
"""


class DisplacementAgent(BaseAgent):
    agent_name = "displacement"

    def __init__(self):
        super().__init__()
        self.logger = get_logger("displacement")

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    async def run(
        self,
        skills: list[dict],
        db: AsyncSession,
    ) -> list[dict]:
        """
        Score each unique skill in `skills` for AI displacement risk.

        `skills` is the output of NlpAgent.run() — list of skill frequency records.
        Each record must have 'canonical_name' and optionally 'co_occurrences'.

        Returns a list of displacement records, one per skill.
        """
        results: list[dict] = []

        with timed_operation(self.logger, "displacement", "run", skill_count=len(skills)):
            for skill_record in skills:
                canonical = skill_record.get("canonical_name", "")
                if not canonical:
                    continue

                try:
                    scored = await self._score_skill(skill_record, db)
                    results.append(scored)
                except (AgentError, ValidationError) as e:
                    self.logger.warning(
                        "skill_score_failed",
                        skill=canonical,
                        error=str(e),
                    )
                    # Neutral fallback — don't block the pipeline
                    results.append(_neutral_score(canonical))

        self.logger.info(
            "displacement_complete",
            total=len(skills),
            scored=len(results),
        )
        return results

    # ------------------------------------------------------------------
    # Per-skill scoring
    # ------------------------------------------------------------------

    async def _score_skill(
        self,
        skill_record: dict,
        db: AsyncSession,
    ) -> dict:
        canonical = skill_record["canonical_name"]
        co_ctx = _build_cooccurrence_context(skill_record.get("co_occurrences", []))

        # Build cache key from canonical name + co-occurrence context
        cache_input = f"{canonical}:{co_ctx}"
        cache_key = cache_mod.make_cache_key("displacement", cache_input)

        # Cache check
        cached_val = await cache_mod.get(
            db, cache_key,
            model_name=settings.LLM_MODEL,
            prompt_hash=_PROMPT_HASH,
            ttl_days=30,
        )
        cache_hit = cached_val is not None
        cache_age_days = None  # would require storing created_at per entry

        # Preflight — warns on cache hit, hard-stops if canonical missing
        self.preflight("score", {
            "canonical_name": canonical,
            "cache_hit": cache_hit,
            "cache_age_days": cache_age_days,
        })

        if cache_hit:
            result = cached_val
            if isinstance(result, str):
                result = json.loads(result)
            result["canonical_name"] = canonical
            return result

        # LLM call
        prompt = _USER_PROMPT_TEMPLATE.format(
            skill=canonical,
            cooccurrence_context=co_ctx or "none provided",
        )

        raw, tokens_used = await self.llm_call(
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            operation=f"displacement_score:{canonical}",
            max_tokens=512,
            temperature=0.2,
            role="jd_extractor",
        )

        parsed = self.parse_json(raw)

        # Derive quadrant from scores
        parsed["canonical_name"] = canonical
        parsed["quadrant"] = _derive_quadrant(
            parsed.get("irreplaceability_score", 50),
            parsed.get("ai_risk_score", 50),
        )

        # Validate
        self.validate(parsed)

        # Cache result
        await cache_mod.set(
            db, cache_key,
            value=parsed,
            model_name=settings.LLM_MODEL,
            prompt_hash=_PROMPT_HASH,
            ttl_days=30,
        )
        await db.commit()

        self.logger.info(
            "skill_scored",
            skill=canonical,
            quadrant=parsed["quadrant"],
            irreplaceability=parsed.get("irreplaceability_score"),
            ai_risk=parsed.get("ai_risk_score"),
            tokens=tokens_used,
        )

        return parsed


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _derive_quadrant(irreplaceability: float, ai_risk: float) -> str:
    """
    2x2 matrix placement:
      high irrepl (>= 50) + low ai_risk (<  50) → future_proof
      high irrepl (>= 50) + high ai_risk(>= 50) → leverage
      low  irrepl (<  50) + high ai_risk(>= 50) → endangered
      low  irrepl (<  50) + low  ai_risk(<  50) → commoditized
    """
    high_irrepl = irreplaceability >= 50
    high_risk = ai_risk >= 50

    if high_irrepl and not high_risk:
        return "future_proof"
    if high_irrepl and high_risk:
        return "leverage"
    if not high_irrepl and high_risk:
        return "endangered"
    return "commoditized"


def _build_cooccurrence_context(co_occurrences: list[dict]) -> str:
    """Format top co-occurring skills as a comma-separated string."""
    top = co_occurrences[:5] if co_occurrences else []
    return ", ".join(c.get("skill", "") for c in top if c.get("skill"))


def _neutral_score(canonical: str) -> dict:
    """Fallback displacement record when scoring fails."""
    return {
        "canonical_name": canonical,
        "irreplaceability_score": 50,
        "ai_risk_score": 50,
        "quadrant": "commoditized",
        "half_life_months": 36,
        "trajectory": "stable",
        "bridge_recommendation": (
            "Unable to assess — scoring failed. "
            "Focus on the human judgment and contextual application of this skill."
        ),
        "ai_tasks_pct": 50,
    }
