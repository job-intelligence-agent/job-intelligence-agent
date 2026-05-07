"""
Gap Agent — resume vs market diff + bridge recommendations.

Pipeline:
  1. Preflight: resume_profile + skill_frequencies required; warn if no displacement scores
  2. Resolve resume skills to canonical names via taxonomy synonym map
  3. Cross-reference canonicals against market frequency data
  4. Classify each resume skill: aligned / commoditized
  5. Identify market gaps (high-frequency skills absent from resume)
  6. Rank gaps by: frequency_pct * irreplaceability_score (descending)
  7. LLM call to generate bridge recommendations + learning time per gap
  8. Validate output, return structured gap analysis

No LLM is used for the diff itself — only for per-gap bridge recommendations.
"""
import json
from pathlib import Path
from typing import Optional

from agents.base_agent import BaseAgent, AgentError, ValidationError
from agents.nlp_agent import _tokenize, _build_cooccurrence
from services.logger import get_logger, timed_operation
from config import settings

from scrapers.board_catalog import find_taxonomy_dir as _find_tax_dir
_TAXONOMY_PATH = _find_tax_dir() / "skills.json"

# Frequency threshold above which an absent skill qualifies as a gap
GAP_FREQUENCY_THRESHOLD = 15.0  # % of jobs requiring the skill

# Max gaps to include in the learning path (prevent overwhelming output)
MAX_LEARNING_PATH_ITEMS = 10

_SYSTEM_PROMPT = """\
You are a technical career advisor. You generate specific, actionable skill-gap \
bridge recommendations. Respond with valid JSON only — no prose outside the JSON.\
"""

_BRIDGE_PROMPT_TEMPLATE = """\
A professional has a skill gap in: {skills_list}

Market context:
{gap_context}

For each gap skill, provide:
- bridge_recommendation: 1-2 sentences on what specifically to build/study to fill this gap
- learning_time_weeks: estimated weeks of focused learning (be realistic, not aspirational)
- priority: "critical" | "high" | "medium" based on frequency and irreplaceability

Return a JSON array matching this structure:
[
  {{
    "canonical_name": "<skill>",
    "bridge_recommendation": "<string>",
    "learning_time_weeks": <int>,
    "priority": "<critical|high|medium>"
  }},
  ...
]
"""


class GapAgent(BaseAgent):
    agent_name = "gap"

    def __init__(self):
        super().__init__()
        self._taxonomy = self._load_taxonomy()
        self._canonical_map = self._build_canonical_map()
        self.logger = get_logger("gap")

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    async def run(
        self,
        resume_profile: dict,
        skill_frequencies: list[dict],
        displacement_scores: Optional[list[dict]] = None,
        scan_age_days: int = 0,
    ) -> dict:
        """
        Compare resume skills against market frequency data.

        resume_profile: output of ResumeAgent — must have 'skills' list
        skill_frequencies: output of NlpAgent — list of frequency records
        displacement_scores: output of DisplacementAgent — used for gap ranking
        scan_age_days: age of the market scan (for staleness warning)

        Returns dict with: strengths, gaps, resume_alignment_pct, priority_learning_path
        """
        self.preflight("analyze", {
            "resume_profile": resume_profile,
            "skill_frequencies": skill_frequencies,
            "displacement_scores": displacement_scores,
            "scan_age_days": scan_age_days,
        })

        with timed_operation(self.logger, "gap", "run"):
            # Step 1: resolve resume skills to canonical names
            resume_canonicals = self._resolve_resume_skills(
                resume_profile.get("skills", [])
            )

            # Step 2: build lookup maps from market data
            freq_map = {r["canonical_name"]: r for r in skill_frequencies}
            displacement_map: dict[str, dict] = {}
            if displacement_scores:
                displacement_map = {
                    d["canonical_name"]: d for d in displacement_scores
                }

            # Step 3: classify resume skills
            strengths = _classify_strengths(
                resume_canonicals, freq_map, displacement_map
            )

            # Step 4: identify gaps — high-frequency market skills not in resume
            raw_gaps = _identify_gaps(
                resume_canonicals, freq_map, displacement_map
            )

            # Step 5: alignment percentage
            market_skills_covered = set(resume_canonicals) & set(freq_map.keys())
            total_market_skills = len(freq_map)
            alignment_pct = (
                round(len(market_skills_covered) / total_market_skills * 100, 1)
                if total_market_skills else 0.0
            )

            # Step 6: LLM bridge recommendations for top gaps
            top_gaps = raw_gaps[:MAX_LEARNING_PATH_ITEMS]
            if top_gaps:
                top_gaps = await self._enrich_gaps_with_bridges(top_gaps)

            result = {
                "strengths": strengths,
                "gaps": top_gaps,
                "resume_alignment_pct": alignment_pct,
                "priority_learning_path": [
                    g["canonical_name"] for g in top_gaps
                    if g.get("priority") in ("critical", "high")
                ],
            }

        self.validate(result)

        self.logger.info(
            "gap_analysis_complete",
            strengths=len(strengths),
            gaps=len(top_gaps),
            alignment_pct=alignment_pct,
        )
        return result

    # ------------------------------------------------------------------
    # Synonym resolution for resume skills
    # ------------------------------------------------------------------

    def _resolve_resume_skills(self, raw_skills: list) -> set[str]:
        """Map raw resume skill strings to taxonomy canonical names."""
        canonicals: set[str] = set()
        for skill in raw_skills:
            if not isinstance(skill, str):
                continue
            tokens = _tokenize(skill)
            # Try full phrase first, then individual tokens
            phrase = " ".join(tokens)
            if phrase in self._canonical_map:
                canonicals.add(self._canonical_map[phrase])
                continue
            for tok in tokens:
                if tok in self._canonical_map:
                    canonicals.add(self._canonical_map[tok])
        return canonicals

    # ------------------------------------------------------------------
    # LLM bridge generation
    # ------------------------------------------------------------------

    async def _enrich_gaps_with_bridges(self, gaps: list[dict]) -> list[dict]:
        """Add bridge_recommendation + learning_time_weeks to each gap via LLM."""
        skill_names = [g["canonical_name"] for g in gaps]
        gap_context = "\n".join(
            f"- {g['canonical_name']}: appears in {g['frequency_pct']}% of jobs, "
            f"irreplaceability={g.get('irreplaceability_score', 'unknown')}"
            for g in gaps
        )

        prompt = _BRIDGE_PROMPT_TEMPLATE.format(
            skills_list=", ".join(skill_names),
            gap_context=gap_context,
        )

        try:
            raw, _ = await self.llm_call(
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                operation="gap_bridge_recs",
                max_tokens=1024,
                temperature=0.3,
                role="jd_extractor",
            )
            enrichments = self.parse_json(raw)

            if isinstance(enrichments, list):
                enrich_map = {e["canonical_name"]: e for e in enrichments if isinstance(e, dict)}
                for gap in gaps:
                    cn = gap["canonical_name"]
                    if cn in enrich_map:
                        gap.update({
                            "bridge_recommendation": enrich_map[cn].get("bridge_recommendation", ""),
                            "learning_time_weeks": enrich_map[cn].get("learning_time_weeks", 8),
                            "priority": enrich_map[cn].get("priority", "medium"),
                        })
                    else:
                        gap.setdefault("bridge_recommendation", _default_bridge(cn))
                        gap.setdefault("learning_time_weeks", 8)
                        gap.setdefault("priority", "medium")
        except Exception as e:
            self.logger.warning("bridge_llm_failed", error=str(e))
            for gap in gaps:
                gap.setdefault("bridge_recommendation", _default_bridge(gap["canonical_name"]))
                gap.setdefault("learning_time_weeks", 8)
                gap.setdefault("priority", "medium")

        return gaps

    # ------------------------------------------------------------------
    # Taxonomy helpers
    # ------------------------------------------------------------------

    def _load_taxonomy(self) -> dict:
        try:
            with open(_TAXONOMY_PATH) as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            raise AgentError(f"[gap] Cannot load taxonomy: {e}") from e

    def _build_canonical_map(self) -> dict[str, str]:
        mapping: dict[str, str] = {}
        for canonical, synonyms in self._taxonomy.get("canonical_skills", {}).items():
            mapping[canonical.lower()] = canonical
            for syn in synonyms:
                mapping[syn.lower()] = canonical
        return mapping


# ---------------------------------------------------------------------------
# Pure helper functions
# ---------------------------------------------------------------------------

def _classify_strengths(
    resume_canonicals: set[str],
    freq_map: dict[str, dict],
    displacement_map: dict[str, dict],
) -> list[dict]:
    """
    Classify resume skills that overlap with market data.
    Returns list sorted by frequency_pct descending.
    """
    strengths = []
    for canonical in resume_canonicals:
        if canonical not in freq_map:
            continue
        freq_rec = freq_map[canonical]
        disp_rec = displacement_map.get(canonical, {})
        quadrant = disp_rec.get("quadrant", "commoditized")
        strengths.append({
            "canonical_name": canonical,
            "frequency_pct": freq_rec.get("frequency_pct", 0.0),
            "hard_req_pct": freq_rec.get("hard_req_pct", 0.0),
            "quadrant": quadrant,
            "irreplaceability_score": disp_rec.get("irreplaceability_score", 50),
        })
    return sorted(strengths, key=lambda x: x["frequency_pct"], reverse=True)


def _identify_gaps(
    resume_canonicals: set[str],
    freq_map: dict[str, dict],
    displacement_map: dict[str, dict],
) -> list[dict]:
    """
    Find high-frequency market skills absent from resume.
    Ranked by: frequency_pct * (irreplaceability_score / 100) descending.
    """
    gaps = []
    for canonical, freq_rec in freq_map.items():
        freq_pct = freq_rec.get("frequency_pct", 0.0)
        if canonical in resume_canonicals or freq_pct < GAP_FREQUENCY_THRESHOLD:
            continue

        disp_rec = displacement_map.get(canonical, {})
        irrepl = disp_rec.get("irreplaceability_score", 50)
        rank_score = freq_pct * (irrepl / 100)

        gaps.append({
            "canonical_name": canonical,
            "frequency_pct": freq_pct,
            "hard_req_pct": freq_rec.get("hard_req_pct", 0.0),
            "irreplaceability_score": irrepl,
            "quadrant": disp_rec.get("quadrant", "commoditized"),
            "rank_score": rank_score,
            "bridge_recommendation": "",
        })

    return sorted(gaps, key=lambda x: x["rank_score"], reverse=True)


def _default_bridge(skill: str) -> str:
    return (
        f"Build hands-on projects using {skill} to demonstrate proficiency. "
        f"Focus on production-relevant scenarios, not just tutorials."
    )
