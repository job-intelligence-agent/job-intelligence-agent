from skills.base_skill import BaseSkill, PreflightResult, ValidationResult
from skills.validators import schema_validator, hallucination_guard, confidence_validator


class ResumeSkill(BaseSkill):
    name = "resume"

    # ------------------------------------------------------------------
    # Section 1 — Responsibility manifest
    # ------------------------------------------------------------------

    @property
    def owns(self) -> list[str]:
        return [
            "PDF and DOCX resume text extraction",
            "PII stripping before any LLM call",
            "structured profile extraction via LLM",
            "resume parse result caching (permanent until new upload)",
            "file hash deduplication (never re-parse the same resume)",
        ]

    @property
    def does_not_own(self) -> list[str]:
        return [
            "job scraping (→ scrape_agent)",
            "skill frequency analysis (→ nlp_agent)",
            "gap analysis (→ gap_agent)",
            "storing raw resume with PII anywhere except local SQLite",
        ]

    # ------------------------------------------------------------------
    # Section 2 — Risk register
    # ------------------------------------------------------------------

    @property
    def risk_register(self) -> list[dict]:
        return [
            {
                "risk": "PII not scrubbed before LLM call",
                "severity": "high",
                "handler": "Hard stop. preflight_check refuses operation. "
                           "pii_scrubber.assert_no_pii() double-checks before submit.",
            },
            {
                "risk": "LLM hallucinates skills or job titles not in resume",
                "severity": "high",
                "handler": "hallucination_guard grounds every extracted field against "
                           "raw resume text. Ungrounded fields: confidence=0, flagged.",
            },
            {
                "risk": "Resume parse returns empty skills list",
                "severity": "medium",
                "handler": "Validation fails. Re-prompt once with explicit extraction "
                           "instruction. If still empty, alert user and halt scan.",
            },
            {
                "risk": "PDF is scanned image (no text layer)",
                "severity": "medium",
                "handler": "pdfplumber returns empty text. Detect and alert user to "
                           "upload a text-based PDF or DOCX.",
            },
            {
                "risk": "Cache poisoned by wrong prompt version",
                "severity": "low",
                "handler": "Cache key includes prompt_version_hash. Mismatch forces re-parse.",
            },
        ]

    # ------------------------------------------------------------------
    # Section 4 — Output contract
    # ------------------------------------------------------------------

    @property
    def output_schema(self) -> dict:
        return {
            "title": {"type": str, "required": True, "non_empty": True},
            "skills": {"type": list, "required": True, "non_empty": True},
            "years_experience": {"type": int, "required": True, "min": 0, "max": 50},
            "education": {"type": str, "required": False},
            "companies": {"type": list, "required": True},
            "certifications": {"type": list, "required": False},
        }

    # ------------------------------------------------------------------
    # Section 5 — Confidence thresholds
    # ------------------------------------------------------------------

    @property
    def confidence_thresholds(self) -> dict[str, float]:
        return {
            "title": 0.85,
            "skills": 0.80,
            "years_experience": 0.75,
            "education": 0.70,
            "companies": 0.80,
        }

    # ------------------------------------------------------------------
    # Section 3 — Preflight
    # ------------------------------------------------------------------

    def preflight_check(self, operation: str, context: dict) -> PreflightResult:
        if operation == "parse":
            if not context.get("pii_scrubbed"):
                return PreflightResult.stop(
                    "PII must be scrubbed before LLM parse — call pii_scrubber.scrub() first"
                )
            if context.get("resume_text_length", 9999) < 100:
                return PreflightResult.stop(
                    "Resume text is too short — likely a scanned image or empty file"
                )

        if operation == "cache_lookup":
            if not context.get("file_hash"):
                return PreflightResult.stop("file_hash required for cache lookup")

        return PreflightResult.green()

    def validate_output(self, output, source_text: str = "") -> ValidationResult:
        valid, errors = schema_validator.validate(output, self.output_schema)
        if not valid:
            return ValidationResult.fail(*errors)

        warnings = []

        # Hallucination guard — ground skills and title against source text
        if source_text:
            fields_to_ground = ["title", "skills", "companies", "certifications"]
            scores = hallucination_guard.check(output, source_text, fields_to_ground)

            ungrounded = [f for f, s in scores.items() if s == 0.0]
            if ungrounded:
                return ValidationResult.fail(
                    f"Hallucination detected: fields not grounded in source: {ungrounded}"
                )

            low = [f for f, s in scores.items() if 0.0 < s < self.confidence_thresholds.get(f, 0.8)]
            if low:
                warnings.extend([f"Low confidence: {f}" for f in low])

        result = ValidationResult.ok()
        result.warnings = warnings
        return result
