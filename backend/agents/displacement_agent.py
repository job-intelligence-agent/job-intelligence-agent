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
from services import checkpoint as cp
from services.logger import get_logger, timed_operation
from config import settings

# Prompt version — bump when prompt wording changes to invalidate cache
_PROMPT_VERSION = "displacement_v4"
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
  "trajectory": <MUST be exactly one of: "stable", "accelerating", "plateauing", "declining" — NO other values allowed>,
  "ai_tasks_pct": <int 0-100, % of tasks AI can currently handle>,
  "bridge_recommendation": <string, 1-2 sentences: what human capability sits above this skill that AI cannot reach>
}}

Scoring guidance — use the full range, not just the middle:
- Cloud infra skills (aws, gcp, azure): HIGH ai_risk (60-80), MEDIUM irreplaceability (40-60) → "leverage" or "endangered"
- Scripting/automation (python, bash): HIGH ai_risk (65-85), MEDIUM-LOW irreplaceability (30-55) → "endangered" or "commoditized"
- Security operations (incident response, threat hunting): LOW-MEDIUM ai_risk (20-45), HIGH irreplaceability (65-85) → "future_proof"
- Creative/judgment-heavy (threat modeling, architecture): VERY LOW ai_risk (10-30), VERY HIGH irreplaceability (75-95) → "future_proof"
- Commoditized tools (nmap, basic vuln scanning): HIGH ai_risk (60-75), LOW irreplaceability (25-45) → "commoditized" or "endangered"
- Emerging AI-adjacent skills (llm, mlops, rag): MEDIUM ai_risk (35-55), HIGH irreplaceability (60-80) → "leverage" or "future_proof"

Rules:
- DO NOT default to 70/30 — scores must reflect actual AI automation reality for this specific skill
- irreplaceability_score + ai_risk_score do NOT need to sum to 100
- bridge_recommendation must name a specific human capability that differentiates this skill
- half_life_months: commoditized skills = 12-24, stable = 36-60, future-proof = 72-120+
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
        scan_id: Optional[int] = None,
    ) -> list[dict]:
        """
        Score each unique skill in `skills` for AI displacement risk.

        `skills` is the output of NlpAgent.run() — list of skill frequency records.
        Each record must have 'canonical_name' and optionally 'co_occurrences'.

        When `scan_id` is provided, the agent writes per-skill cursor progress
        for the SSE feed and a future mid-stage resume.

        Returns a list of displacement records, one per skill.
        """
        results: list[dict] = []
        total = len(skills)

        with timed_operation(self.logger, "displacement", "run", skill_count=total):
            for idx, skill_record in enumerate(skills):
                canonical = skill_record.get("canonical_name", "")
                if not canonical:
                    continue

                if scan_id is not None:
                    await cp.set_operation(
                        db, scan_id,
                        f"Scoring AI risk for '{canonical}' ({idx + 1}/{total})",
                    )

                try:
                    scored = await self._score_skill(skill_record, db)
                except (AgentError, ValidationError) as e:
                    self.logger.warning(
                        "skill_score_failed",
                        skill=canonical,
                        error=str(e),
                    )
                    # Neutral fallback — don't block the pipeline
                    scored = _neutral_score(canonical)
                # Preserve co_occurrences for the downstream clustering pass.
                # _score_skill returns only the scoring output; without this
                # carry-over, _assign_clusters sees empty co-occurrence lists
                # and degenerates into 1-skill-per-cluster.
                scored["co_occurrences"] = skill_record.get("co_occurrences", [])
                scored["frequency_pct"] = skill_record.get("frequency_pct", 0)
                results.append(scored)

                if scan_id is not None:
                    await cp.update_job_cursor(
                        db, scan_id, "displacement", idx + 1, total=total
                    )

        # Assign cluster_ids after all skills scored (needs full co-occurrence context)
        results = _assign_clusters(results)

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
        """
        Double-scoring with divergence detection (Improvement 7).

        On cache miss the LLM is called twice with temperature=0.2. The
        ai_risk_score divergence between the two responses determines
        confidence:
          divergence <= 12  → average,  confidence "high"   (1.0)
          divergence <= 25  → average,  confidence "medium" (0.66)
          divergence  > 25  → call 3rd LLM, take median, confidence "low" (0.33)

        Cache hits skip double-scoring entirely (already-paid result is reused).
        """
        canonical = skill_record["canonical_name"]
        co_ctx = _build_cooccurrence_context(skill_record.get("co_occurrences", []))

        cache_input = f"{canonical}:{co_ctx}"
        cache_key = cache_mod.make_cache_key("displacement", cache_input)

        cached_val = await cache_mod.get(
            db, cache_key,
            model_name=settings.LLM_MODEL,
            prompt_hash=_PROMPT_HASH,
            ttl_days=30,
        )
        cache_hit = cached_val is not None

        self.preflight("score", {
            "canonical_name": canonical,
            "cache_hit": cache_hit,
            "cache_age_days": None,
        })

        if cache_hit:
            result = cached_val
            if isinstance(result, str):
                result = json.loads(result)
            result["canonical_name"] = canonical
            if result.get("urgency_score") is None:
                result["urgency_score"] = _compute_urgency(result)
            return result

        # First two scores — run sequentially so we can short-circuit on agreement.
        score_a = await self._run_one_score(canonical, co_ctx)
        score_b = await self._run_one_score(canonical, co_ctx)

        ai_a = score_a.get("ai_risk_score", 50)
        ai_b = score_b.get("ai_risk_score", 50)
        divergence = abs(ai_a - ai_b)

        if divergence <= 12:
            final = _average_scores(score_a, score_b)
            confidence_label = "high"
            confidence_score = 1.0
        elif divergence <= 25:
            final = _average_scores(score_a, score_b)
            confidence_label = "medium"
            confidence_score = 0.66
        else:
            score_c = await self._run_one_score(canonical, co_ctx)
            final = _median_scores(score_a, score_b, score_c)
            confidence_label = "low"
            confidence_score = 0.33

        final["canonical_name"] = canonical
        final["divergence"] = divergence
        final["confidence_label"] = confidence_label
        # Numeric confidence persists into the existing Skill.confidence column
        final["confidence"] = confidence_score

        # Quadrant derived from final (averaged/median) scores
        final["quadrant"] = _derive_quadrant(
            final.get("irreplaceability_score", 50),
            final.get("ai_risk_score", 50),
        )

        self.validate(final)

        await cache_mod.set(
            db, cache_key,
            value=final,
            model_name=settings.LLM_MODEL,
            prompt_hash=_PROMPT_HASH,
            ttl_days=30,
        )
        await db.commit()

        self.logger.info(
            "skill_scored",
            skill=canonical,
            quadrant=final["quadrant"],
            irreplaceability=final.get("irreplaceability_score"),
            ai_risk=final.get("ai_risk_score"),
            divergence=divergence,
            confidence=confidence_label,
        )

        final["urgency_score"] = _compute_urgency(final)
        return final

    async def _run_one_score(self, canonical: str, co_ctx: str) -> dict:
        """Run a single displacement scoring LLM call and parse + normalise it."""
        prompt = _USER_PROMPT_TEMPLATE.format(
            skill=canonical,
            cooccurrence_context=co_ctx or "none provided",
        )
        raw, _tokens = await self.llm_call(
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
        parsed["trajectory"] = _normalise_trajectory(parsed.get("trajectory", "stable"))
        return parsed


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Numeric fields combined when merging multiple LLM scoring runs (Improvement 7).
_SCORE_NUMERIC_FIELDS = (
    "irreplaceability_score",
    "ai_risk_score",
    "half_life_months",
    "ai_tasks_pct",
)


def _average_scores(a: dict, b: dict) -> dict:
    """Return a new score dict whose numeric fields are the mean of a and b."""
    out: dict = {}
    out.update(a)
    for field in _SCORE_NUMERIC_FIELDS:
        va = a.get(field)
        vb = b.get(field)
        if va is not None and vb is not None:
            out[field] = round((va + vb) / 2, 2)
    # Non-numeric fields: prefer b's bridge_recommendation/trajectory only when
    # a's are missing; otherwise keep a (already in out).
    for field in ("bridge_recommendation", "trajectory"):
        if not out.get(field):
            out[field] = b.get(field)
    return out


def _median_scores(a: dict, b: dict, c: dict) -> dict:
    """Return a new score dict whose numeric fields are the median across a, b, c."""
    out: dict = {}
    out.update(b)  # start from middle one structurally
    for field in _SCORE_NUMERIC_FIELDS:
        vals = [d.get(field) for d in (a, b, c) if d.get(field) is not None]
        if not vals:
            continue
        vals.sort()
        out[field] = vals[len(vals) // 2]
    for field in ("bridge_recommendation", "trajectory"):
        if not out.get(field):
            out[field] = a.get(field) or c.get(field)
    return out


def _derive_quadrant(irreplaceability: float, ai_risk: float) -> str:
    """
    2x2 matrix placement:
      high irrepl (>= 50) + low ai_risk (<  50) → future_proof
      high irrepl (>= 50) + high ai_risk(>= 50) → leverage
      low  irrepl (<  50) + high ai_risk(>= 50) → fading
      low  irrepl (<  50) + low  ai_risk(<  50) → automated
    """
    high_irrepl = irreplaceability >= 50
    high_risk = ai_risk >= 50

    if high_irrepl and not high_risk:
        return "future_proof"
    if high_irrepl and high_risk:
        return "leverage"
    if not high_irrepl and high_risk:
        return "fading"
    return "automated"


_TRAJECTORY_NORMALISE: dict[str, str] = {
    # Quadrant names the LLM sometimes uses by mistake
    "fading": "declining",
    "automated": "declining",
    "endangered": "declining",
    "commoditized": "declining",
    "leverage": "stable",
    "future_proof": "stable",
    # Accept v2 synonyms
    "increasing": "accelerating",
    "decreasing": "declining",
    "flat": "stable",
}

_VALID_TRAJECTORIES = {"stable", "accelerating", "plateauing", "declining"}


def _normalise_trajectory(raw: str) -> str:
    """Map any LLM trajectory response to a valid value."""
    if not raw:
        return "stable"
    lower = raw.lower().strip()
    if lower in _VALID_TRAJECTORIES:
        return lower
    return _TRAJECTORY_NORMALISE.get(lower, "stable")


def _build_cooccurrence_context(co_occurrences: list[dict]) -> str:
    """Format top co-occurring skills as a comma-separated string."""
    top = co_occurrences[:5] if co_occurrences else []
    return ", ".join(c.get("skill", "") for c in top if c.get("skill"))


def _compute_urgency(parsed: dict) -> float:
    """
    Composite urgency score 1-10.
    Combines AI risk, replaceability, trajectory velocity, and half-life.
    Higher = act sooner.
    """
    ai_risk = parsed.get("ai_risk_score", 50)
    irrepl = parsed.get("irreplaceability_score", 50)
    traj = parsed.get("trajectory", "stable")
    half_life = parsed.get("half_life_months", 36)

    # Base: high risk + low irreplaceability = high urgency
    base = (ai_risk * 0.45 + (100 - irrepl) * 0.35) / 100  # 0-1

    # Trajectory multiplier
    traj_boost = {"accelerating": 1.25, "declining": 1.15, "plateauing": 1.05, "stable": 1.0}.get(traj, 1.0)

    # Half-life penalty: shorter remaining life = more urgent
    hl = max(1, half_life or 36)
    hl_factor = 1.0 + max(0, (36 - hl) / 36) * 0.3  # up to +30% for skills with <36 month half-life

    raw = base * traj_boost * hl_factor * 10  # scale 0-10
    return round(min(10.0, max(1.0, raw)), 1)


def _assign_clusters(results: list[dict]) -> list[dict]:
    """
    Assign cluster_id to each skill based on co-occurrence similarity.
    Greedy approach: most frequent skill seeds a cluster; all skills that
    co-occur with it above threshold join; repeat for remaining skills.
    """
    if not results:
        return results

    # Build co-occurrence map
    co_map: dict[str, set[str]] = {}
    for r in results:
        name = r["canonical_name"]
        co_map[name] = set()
        for co in r.get("co_occurrences", []):
            co_skill = co.get("skill", "") if isinstance(co, dict) else ""
            if co_skill:
                co_map[name].add(co_skill)

    # Sort by frequency descending for seeding
    sorted_results = sorted(results, key=lambda x: x.get("frequency_pct", 0), reverse=True)
    assigned: dict[str, str] = {}
    cluster_counter = 0

    for seed in sorted_results:
        seed_name = seed["canonical_name"]
        if seed_name in assigned:
            continue

        cluster_label = _infer_cluster_name(seed_name, seed.get("co_occurrences", []))
        cluster_id = f"cluster_{cluster_counter}_{cluster_label}"
        assigned[seed_name] = cluster_id
        cluster_counter += 1

        # Pull in co-occurring skills not yet assigned
        for co_name in co_map.get(seed_name, set()):
            if co_name not in assigned:
                assigned[co_name] = cluster_id

    # Apply and handle unassigned (isolated skills get their own cluster)
    for r in results:
        name = r["canonical_name"]
        if name not in assigned:
            assigned[name] = f"cluster_{cluster_counter}_{name.replace(' ', '_')}"
            cluster_counter += 1
        r["cluster_id"] = assigned[name]

    return results


_CLUSTER_DOMAIN_KEYWORDS: dict[str, str] = {
    "security": "Security",
    "cloud": "Cloud",
    "aws": "Cloud",
    "gcp": "Cloud",
    "azure": "Cloud",
    "kubernetes": "Platform",
    "docker": "Platform",
    "terraform": "Platform",
    "python": "Languages",
    "javascript": "Languages",
    "java": "Languages",
    "golang": "Languages",
    "rust": "Languages",
    "ml": "AI/ML",
    "llm": "AI/ML",
    "data": "Data",
    "sql": "Data",
    "incident": "SecOps",
    "threat": "SecOps",
    "soc": "SecOps",
    "devops": "DevOps",
    "ci": "DevOps",
    "sre": "DevOps",
}


def _infer_cluster_name(skill: str, co_occurrences: list) -> str:
    """Infer a human-readable cluster name from a skill and its co-occurrences."""
    all_terms = [skill] + [c.get("skill", "") if isinstance(c, dict) else "" for c in co_occurrences[:3]]
    for term in all_terms:
        for keyword, domain in _CLUSTER_DOMAIN_KEYWORDS.items():
            if keyword in term.lower():
                return domain.lower().replace("/", "_")
    return skill.replace(" ", "_")[:20]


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
