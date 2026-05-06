from skills.base_skill import BaseSkill, PreflightResult, ValidationResult
from skills.validators import schema_validator, confidence_validator, hallucination_guard


class NlpSkill(BaseSkill):
    name = "nlp"

    # ------------------------------------------------------------------
    # Section 1 — Responsibility manifest
    # ------------------------------------------------------------------

    @property
    def owns(self) -> list[str]:
        return [
            "entity extraction: skills, tools, certs, years, education requirements",
            "synonym resolution via taxonomy/skills.json BEFORE any LLM call",
            "hard requirement vs preferred/nice-to-have classification",
            "frequency scoring per skill across all scanned jobs",
            "co-occurrence analysis (which skills appear together)",
            "seniority tagging per job before frequency roll-up",
            "boilerplate filtering before extraction",
        ]

    @property
    def does_not_own(self) -> list[str]:
        return [
            "AI displacement scoring (→ displacement_agent)",
            "gap analysis against resume (→ gap_agent)",
            "scraping job text (→ scrape_agent)",
            "salary extraction (→ normalizer service)",
        ]

    # ------------------------------------------------------------------
    # Section 2 — Risk register
    # ------------------------------------------------------------------

    @property
    def risk_register(self) -> list[dict]:
        return [
            {
                "risk": "Synonym collision (k8s mapped to wrong canonical)",
                "severity": "high",
                "handler": "Taxonomy file is source of truth. LLM disambiguation only "
                           "called when taxonomy has no match. Log all taxonomy misses.",
            },
            {
                "risk": "Boilerplate contaminates frequency data",
                "severity": "high",
                "handler": "boilerplate_blacklist applied before extraction. "
                           "Any skill matching a blacklist phrase → discarded.",
            },
            {
                "risk": "LLM hallucinates skills not in job description",
                "severity": "high",
                "handler": "hallucination_guard grounds every extracted skill against "
                           "raw JD text. Ungrounded skills: confidence=0, excluded.",
            },
            {
                "risk": "Seniority conflation (senior role counted as mid)",
                "severity": "medium",
                "handler": "Seniority tagger runs before frequency roll-up. "
                           "Each frequency output includes seniority_breakdown.",
            },
            {
                "risk": "Low job count for tier (thin market day)",
                "severity": "low",
                "handler": "Recency backfill: if fresh jobs < tier threshold, "
                           "backfill from older listings. Log backfill count.",
            },
        ]

    # ------------------------------------------------------------------
    # Section 4 — Output contract (per-skill frequency record)
    # ------------------------------------------------------------------

    @property
    def output_schema(self) -> dict:
        return {
            "canonical_name": {"type": str, "required": True, "non_empty": True},
            "raw_variants": {"type": list, "required": True},
            "frequency_pct": {"type": float, "required": True, "min": 0.0, "max": 100.0},
            "hard_req_pct": {"type": float, "required": True, "min": 0.0, "max": 100.0},
            "nice_to_have_pct": {"type": float, "required": True, "min": 0.0, "max": 100.0},
            "co_occurrences": {"type": list, "required": True},
            "seniority_breakdown": {"type": dict, "required": True},
            "job_count": {"type": int, "required": True, "min": 0},
        }

    # ------------------------------------------------------------------
    # Section 5 — Confidence thresholds
    # ------------------------------------------------------------------

    @property
    def confidence_thresholds(self) -> dict[str, float]:
        return {
            "canonical_name": 0.90,
            "frequency_pct": 0.85,
            "hard_req_pct": 0.80,
            "nice_to_have_pct": 0.75,
            "co_occurrences": 0.70,
        }

    # ------------------------------------------------------------------
    # Section 3 — Preflight
    # ------------------------------------------------------------------

    def preflight_check(self, operation: str, context: dict) -> PreflightResult:
        if not context.get("taxonomy_loaded"):
            return PreflightResult.stop(
                "taxonomy/skills.json must be loaded before NLP extraction"
            )
        if operation == "extract" and context.get("job_count", 0) == 0:
            return PreflightResult.stop("No jobs to extract from — scrape step must run first")
        if operation == "cooccurrence" and not context.get("frequency_complete"):
            return PreflightResult.stop(
                "Co-occurrence analysis must run after core frequency engine completes"
            )
        return PreflightResult.green()

    def validate_output(self, output, source_text: str = "") -> ValidationResult:
        if not isinstance(output, list):
            return ValidationResult.fail("NLP output must be a list of skill frequency dicts")

        errors = []
        warnings = []

        for i, skill in enumerate(output):
            valid, errs = schema_validator.validate(skill, self.output_schema)
            if not valid:
                errors.extend([f"Skill[{i}]: {e}" for e in errs])
                continue

            # Hallucination guard per skill
            if source_text:
                scores = hallucination_guard.check(
                    skill, source_text, ["canonical_name", "raw_variants"]
                )
                ungrounded = [f for f, s in scores.items() if s == 0.0]
                if ungrounded:
                    errors.append(
                        f"Skill[{i}] '{skill.get('canonical_name')}': "
                        f"ungrounded fields {ungrounded}"
                    )

            # Sanity: hard + nice-to-have should not exceed frequency
            hard = skill.get("hard_req_pct", 0)
            nice = skill.get("nice_to_have_pct", 0)
            freq = skill.get("frequency_pct", 0)
            if hard + nice > freq + 5:  # 5% tolerance for rounding
                warnings.append(
                    f"Skill[{i}] '{skill.get('canonical_name')}': "
                    f"hard({hard}) + nice({nice}) > frequency({freq})"
                )

        if errors:
            return ValidationResult.fail(*errors)
        result = ValidationResult.ok()
        result.warnings = warnings
        return result
