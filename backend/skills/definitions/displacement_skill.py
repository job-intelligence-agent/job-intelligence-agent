from skills.base_skill import BaseSkill, PreflightResult, ValidationResult
from skills.validators import schema_validator, confidence_validator

QUADRANTS = {"automated", "fading", "leverage", "future_proof",
             "commoditized", "endangered"}  # legacy values kept for cache compat
CACHE_TTL_DAYS = 30


class DisplacementSkill(BaseSkill):
    name = "displacement"

    # ------------------------------------------------------------------
    # Section 1 — Responsibility manifest
    # ------------------------------------------------------------------

    @property
    def owns(self) -> list[str]:
        return [
            "AI displacement risk scoring per unique skill",
            "quadrant placement (commoditized / endangered / leverage / future_proof)",
            "irreplaceability score calculation (0–100)",
            "half-life estimate in months",
            "bridge recommendation: human layer above the skill AI can't reach",
            "displacement cache management (30-day TTL, model+prompt versioned)",
        ]

    @property
    def does_not_own(self) -> list[str]:
        return [
            "skill frequency analysis (→ nlp_agent)",
            "resume gap analysis (→ gap_agent)",
            "scoring per job posting (displacement scores per unique skill only)",
        ]

    # ------------------------------------------------------------------
    # Section 2 — Risk register
    # ------------------------------------------------------------------

    @property
    def risk_register(self) -> list[dict]:
        return [
            {
                "risk": "Stale cache serving outdated AI risk assessment",
                "severity": "high",
                "handler": "30-day TTL enforced. Model name + prompt version hash "
                           "stored with every entry. Mismatch forces re-score.",
            },
            {
                "risk": "Overconfident trajectory assessment",
                "severity": "high",
                "handler": "LLM prompt explicitly asks for trajectory: "
                           "stable / accelerating / plateauing. "
                           "Confidence < 0.7 → half_life flagged as uncertain.",
            },
            {
                "risk": "Skill conflation across domains "
                        "(e.g. 'Python' scored same for data science and scripting)",
                "severity": "medium",
                "handler": "Prompt includes domain context from surrounding co-occurrence "
                           "data. Cache key includes domain context hash.",
            },
            {
                "risk": "LLM refuses to score a skill (policy refusal)",
                "severity": "low",
                "handler": "Catch refusal pattern. Set irreplaceability_score=50 "
                           "(neutral), quadrant=None, flag as uncertain.",
            },
        ]

    # ------------------------------------------------------------------
    # Section 4 — Output contract (per-skill displacement record)
    # ------------------------------------------------------------------

    @property
    def output_schema(self) -> dict:
        return {
            "canonical_name": {"type": str, "required": True, "non_empty": True},
            "irreplaceability_score": {
                "type": (int, float), "required": True, "min": 0, "max": 100
            },
            "ai_risk_score": {
                "type": (int, float), "required": True, "min": 0, "max": 100
            },
            "quadrant": {
                "type": str, "required": True,
                "enum": list(QUADRANTS),
            },
            "half_life_months": {
                "type": (int, float), "required": True, "min": 0, "max": 360
            },
            "trajectory": {
                "type": str, "required": True,
                "enum": ["stable", "accelerating", "plateauing"],
            },
            "bridge_recommendation": {"type": str, "required": True, "non_empty": True},
            "ai_tasks_pct": {
                "type": (int, float), "required": True, "min": 0, "max": 100
            },
        }

    # ------------------------------------------------------------------
    # Section 5 — Confidence thresholds
    # ------------------------------------------------------------------

    @property
    def confidence_thresholds(self) -> dict[str, float]:
        return {
            "irreplaceability_score": 0.75,
            "ai_risk_score": 0.75,
            "quadrant": 0.80,
            "half_life_months": 0.65,
            "trajectory": 0.70,
            "bridge_recommendation": 0.70,
        }

    # ------------------------------------------------------------------
    # Section 3 — Preflight
    # ------------------------------------------------------------------

    def preflight_check(self, operation: str, context: dict) -> PreflightResult:
        if operation == "score":
            if not context.get("canonical_name"):
                return PreflightResult.stop("canonical_name required for displacement scoring")
            if context.get("cache_hit"):
                return PreflightResult.warn(
                    f"Using cached score from {context.get('cache_age_days', '?')} days ago"
                )
        return PreflightResult.green()

    def validate_output(self, output, source_text: str = "") -> ValidationResult:
        # Schema — allow tuple types for numeric fields
        errors = []
        required = {
            "canonical_name": str,
            "irreplaceability_score": (int, float),
            "ai_risk_score": (int, float),
            "quadrant": str,
            "half_life_months": (int, float),
            "trajectory": str,
            "bridge_recommendation": str,
            "ai_tasks_pct": (int, float),
        }

        if not isinstance(output, dict):
            return ValidationResult.fail("Output must be a dict")

        for field, expected_type in required.items():
            if field not in output:
                errors.append(f"Missing required field: '{field}'")
                continue
            if not isinstance(output[field], expected_type):
                errors.append(f"Field '{field}' wrong type")

        if "quadrant" in output and output["quadrant"] not in QUADRANTS:
            errors.append(f"Invalid quadrant: '{output['quadrant']}'")

        if "trajectory" in output and output["trajectory"] not in {"stable", "accelerating", "plateauing", "declining"}:
            errors.append(f"Invalid trajectory: '{output['trajectory']}'")

        for score_field in ("irreplaceability_score", "ai_risk_score", "ai_tasks_pct"):
            if score_field in output:
                v = output[score_field]
                if isinstance(v, (int, float)) and not (0 <= v <= 100):
                    errors.append(f"Field '{score_field}' must be 0–100, got {v}")

        if errors:
            return ValidationResult.fail(*errors)

        # Consistency check: high ai_risk + high demand → endangered, not future_proof
        warnings = []
        ai_risk = output.get("ai_risk_score", 0)
        irrepl = output.get("irreplaceability_score", 50)
        quadrant = output.get("quadrant")

        if ai_risk > 70 and irrepl > 70:
            warnings.append(
                "High AI risk and high irreplaceability — verify quadrant assignment"
            )

        result = ValidationResult.ok()
        result.warnings = warnings
        return result
