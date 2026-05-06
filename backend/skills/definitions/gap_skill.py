from skills.base_skill import BaseSkill, PreflightResult, ValidationResult
from skills.validators import schema_validator


class GapSkill(BaseSkill):
    name = "gap"

    # ------------------------------------------------------------------
    # Section 1 — Responsibility manifest
    # ------------------------------------------------------------------

    @property
    def owns(self) -> list[str]:
        return [
            "cross-referencing resume skills against market frequency data",
            "classifying resume skills as: market-aligned / commoditized / missing",
            "ranking gaps by demand frequency and irreplaceability score",
            "generating bridge recommendations per gap",
            "estimating learning time per gap (LLM-generated)",
            "producing ordered priority learning path",
        ]

    @property
    def does_not_own(self) -> list[str]:
        return [
            "skill frequency analysis (→ nlp_agent)",
            "displacement scoring (→ displacement_agent)",
            "report formatting (→ report_agent)",
            "resume parsing (→ resume_agent)",
        ]

    # ------------------------------------------------------------------
    # Section 2 — Risk register
    # ------------------------------------------------------------------

    @property
    def risk_register(self) -> list[dict]:
        return [
            {
                "risk": "Resume skills not normalized to taxonomy canonical names",
                "severity": "high",
                "handler": "Gap analysis must use canonical names from taxonomy. "
                           "Raw resume skills passed through synonym resolver first.",
            },
            {
                "risk": "Market data from stale scan used for gap analysis",
                "severity": "medium",
                "handler": "Gap agent always receives scan_id. Validates scan status=completed "
                           "before running. Alerts if scan is older than 7 days.",
            },
            {
                "risk": "LLM over-generates bridge recommendations (padding)",
                "severity": "medium",
                "handler": "Output contract caps bridge_recommendation at 2 sentences. "
                           "hallucination_guard checks learning_time is grounded in "
                           "known ranges (not fantasy numbers).",
            },
            {
                "risk": "False gap: skill present in resume under different name",
                "severity": "medium",
                "handler": "Synonym resolution runs on resume skills before comparison. "
                           "Any gap flagged with confidence < 0.8 is marked uncertain.",
            },
        ]

    # ------------------------------------------------------------------
    # Section 4 — Output contract
    # ------------------------------------------------------------------

    @property
    def output_schema(self) -> dict:
        return {
            "strengths": {"type": list, "required": True},
            "gaps": {"type": list, "required": True},
            "resume_alignment_pct": {
                "type": (int, float), "required": True, "min": 0.0, "max": 100.0
            },
            "priority_learning_path": {"type": list, "required": True},
        }

    # ------------------------------------------------------------------
    # Section 5 — Confidence thresholds
    # ------------------------------------------------------------------

    @property
    def confidence_thresholds(self) -> dict[str, float]:
        return {
            "strengths": 0.85,
            "gaps": 0.85,
            "resume_alignment_pct": 0.80,
            "priority_learning_path": 0.75,
        }

    # ------------------------------------------------------------------
    # Section 3 — Preflight
    # ------------------------------------------------------------------

    def preflight_check(self, operation: str, context: dict) -> PreflightResult:
        if not context.get("resume_profile"):
            return PreflightResult.stop("resume_profile is required for gap analysis")
        if not context.get("skill_frequencies"):
            return PreflightResult.stop("skill_frequencies required — run nlp_agent first")
        if not context.get("displacement_scores"):
            return PreflightResult.warn(
                "displacement_scores not provided — gap ranking will lack irreplaceability data"
            )

        scan_age_days = context.get("scan_age_days", 0)
        if scan_age_days > 7:
            return PreflightResult.warn(
                f"Market data is {scan_age_days} days old — results may be outdated"
            )

        return PreflightResult.green()

    def validate_output(self, output, source_text: str = "") -> ValidationResult:
        if not isinstance(output, dict):
            return ValidationResult.fail("Gap output must be a dict")

        errors = []
        required_fields = ["strengths", "gaps", "resume_alignment_pct", "priority_learning_path"]
        for field in required_fields:
            if field not in output:
                errors.append(f"Missing required field: '{field}'")

        if errors:
            return ValidationResult.fail(*errors)

        # Validate alignment pct range
        align = output.get("resume_alignment_pct", -1)
        if not isinstance(align, (int, float)) or not (0 <= align <= 100):
            errors.append(f"resume_alignment_pct must be 0–100, got {align}")

        # Validate gap items have required sub-fields
        gap_required = {"canonical_name", "frequency_pct", "bridge_recommendation"}
        for i, gap in enumerate(output.get("gaps", [])):
            if not isinstance(gap, dict):
                errors.append(f"Gap[{i}] must be a dict")
                continue
            missing = gap_required - gap.keys()
            if missing:
                errors.append(f"Gap[{i}] missing fields: {missing}")

        if errors:
            return ValidationResult.fail(*errors)
        return ValidationResult.ok()
