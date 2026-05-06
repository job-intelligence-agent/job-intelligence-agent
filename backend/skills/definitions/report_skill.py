from skills.base_skill import BaseSkill, PreflightResult, ValidationResult


class ReportSkill(BaseSkill):
    name = "report"

    # ------------------------------------------------------------------
    # Section 1 — Responsibility manifest
    # ------------------------------------------------------------------

    @property
    def owns(self) -> list[str]:
        return [
            "assembling final output from all upstream agents",
            "uncertainty flagging: surfaces low-confidence fields to UI",
            "per-job card construction with match score",
            "velocity signal computation from SkillHistory",
            "resume drift score calculation",
        ]

    @property
    def does_not_own(self) -> list[str]:
        return [
            "generating any new LLM inferences (report agent is assembly only)",
            "modifying upstream results (read-only consumer of all agent outputs)",
            "skill frequency analysis (→ nlp_agent)",
            "displacement scoring (→ displacement_agent)",
        ]

    # ------------------------------------------------------------------
    # Section 2 — Risk register
    # ------------------------------------------------------------------

    @property
    def risk_register(self) -> list[dict]:
        return [
            {
                "risk": "Missing upstream data (agent failed mid-scan)",
                "severity": "high",
                "handler": "preflight_check warns on missing inputs. "
                           "Report generated with available data + explicit missing-data flags. "
                           "Never presents partial data as complete.",
            },
            {
                "risk": "Uncertainty flags not surfaced (silently passing bad data)",
                "severity": "high",
                "handler": "All __uncertain__ markers from confidence_validator are "
                           "included in report output. UI must render them visibly.",
            },
            {
                "risk": "Job match score computed against stale resume profile",
                "severity": "medium",
                "handler": "Match score uses resume_id from scan record. "
                           "Warns if resume was updated after scan started.",
            },
        ]

    # ------------------------------------------------------------------
    # Section 4 — Output contract
    # ------------------------------------------------------------------

    @property
    def output_schema(self) -> dict:
        return {
            "scan_id": {"type": int, "required": True},
            "frequency": {"type": list, "required": True},
            "displacement": {"type": list, "required": True},
            "gaps": {"type": dict, "required": True},
            "job_cards": {"type": list, "required": True},
            "velocity_signals": {"type": list, "required": False},
            "resume_drift_score": {"type": (int, float), "required": False},
            "uncertainty_flags": {"type": list, "required": True},
            "generated_at": {"type": str, "required": True},
        }

    # ------------------------------------------------------------------
    # Section 5 — Confidence thresholds
    # ------------------------------------------------------------------

    @property
    def confidence_thresholds(self) -> dict[str, float]:
        return {
            "frequency": 0.90,
            "displacement": 0.80,
            "gaps": 0.85,
            "resume_drift_score": 0.70,
        }

    # ------------------------------------------------------------------
    # Section 3 — Preflight
    # ------------------------------------------------------------------

    def preflight_check(self, operation: str, context: dict) -> PreflightResult:
        notes = []
        if not context.get("frequency_data"):
            notes.append("frequency_data missing — frequency section will be empty")
        if not context.get("displacement_data"):
            notes.append("displacement_data missing — displacement section will be empty")
        if not context.get("gap_data"):
            notes.append("gap_data missing — gap section will be empty")

        if notes:
            return PreflightResult(go=True, caution=True, notes=notes)

        return PreflightResult.green()

    def validate_output(self, output, source_text: str = "") -> ValidationResult:
        if not isinstance(output, dict):
            return ValidationResult.fail("Report output must be a dict")

        errors = []
        for field in ("scan_id", "frequency", "displacement", "gaps",
                      "job_cards", "uncertainty_flags", "generated_at"):
            if field not in output:
                errors.append(f"Missing required field: '{field}'")

        if errors:
            return ValidationResult.fail(*errors)

        if not isinstance(output.get("uncertainty_flags"), list):
            errors.append("uncertainty_flags must be a list")

        if errors:
            return ValidationResult.fail(*errors)

        warnings = []
        if len(output.get("job_cards", [])) == 0:
            warnings.append("No job cards in report — scrape may have returned no results")

        result = ValidationResult.ok()
        result.warnings = warnings
        return result
