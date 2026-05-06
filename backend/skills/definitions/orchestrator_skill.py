from skills.base_skill import BaseSkill, PreflightResult, ValidationResult
from skills.validators import schema_validator
from config import settings


class OrchestratorSkill(BaseSkill):
    name = "orchestrator"

    # ------------------------------------------------------------------
    # Section 1 — Responsibility manifest
    # ------------------------------------------------------------------

    @property
    def owns(self) -> list[str]:
        return [
            "key rotation across agents",
            "daily and per-scan spend cap enforcement",
            "agent routing and sequencing",
            "scan lifecycle management (start / pause / resume / complete)",
            "graceful degradation when a source or key is unavailable",
        ]

    @property
    def does_not_own(self) -> list[str]:
        return [
            "parsing resume content (→ resume_agent)",
            "scraping job listings (→ scrape_agent)",
            "NLP frequency analysis (→ nlp_agent)",
            "displacement scoring (→ displacement_agent)",
            "gap analysis (→ gap_agent)",
            "report formatting (→ report_agent)",
        ]

    # ------------------------------------------------------------------
    # Section 2 — Risk register
    # ------------------------------------------------------------------

    @property
    def risk_register(self) -> list[dict]:
        return [
            {
                "risk": "All API keys exhausted mid-scan",
                "severity": "high",
                "handler": "Checkpoint current position, pause scan, alert user. "
                           "Resume automatically when keys are replenished.",
            },
            {
                "risk": "Daily spend cap hit mid-scan",
                "severity": "high",
                "handler": "Immediately stop all LLM calls. Save checkpoint. "
                           "Return partial results. Do not resume until next day.",
            },
            {
                "risk": "Agent returns invalid output schema",
                "severity": "medium",
                "handler": "Re-prompt with correction instruction (max 1 retry). "
                           "On second failure, skip that unit and flag in report.",
            },
            {
                "risk": "All scrapers blocked simultaneously",
                "severity": "medium",
                "handler": "Return whatever jobs were collected before block. "
                           "Alert user. Do not abort entire scan.",
            },
            {
                "risk": "Celery task lost (worker crash)",
                "severity": "medium",
                "handler": "Checkpoint recovers state. Re-queue from cursor on restart.",
            },
        ]

    # ------------------------------------------------------------------
    # Section 4 — Output contract
    # ------------------------------------------------------------------

    @property
    def output_schema(self) -> dict:
        return {
            "scan_id": {"type": int, "required": True},
            "status": {
                "type": str,
                "required": True,
                "enum": ["pending", "in_progress", "completed", "failed", "cancelled"],
            },
            "agents_completed": {"type": list, "required": True},
            "cost_usd_so_far": {"type": float, "required": True, "min": 0.0},
        }

    # ------------------------------------------------------------------
    # Section 5 — Confidence thresholds
    # ------------------------------------------------------------------

    @property
    def confidence_thresholds(self) -> dict[str, float]:
        return {
            "status": 1.0,       # status must always be known
            "scan_id": 1.0,
            "cost_usd_so_far": 0.9,
        }

    # ------------------------------------------------------------------
    # Section 3 — Preflight
    # ------------------------------------------------------------------

    def preflight_check(self, operation: str, context: dict) -> PreflightResult:
        if operation == "start_scan":
            if context.get("active_scans", 0) >= 1:
                return PreflightResult.stop("A scan is already in progress")
            spend = context.get("spend_today_usd", 0.0)
            cap = context.get("daily_cap_usd", settings.DAILY_SPEND_CAP_USD)
            if spend >= cap:
                return PreflightResult.stop(
                    f"Daily spend cap ${cap:.2f} reached (spent ${spend:.4f})"
                )
            est = context.get("estimated_cost_usd", 0.0)
            scan_cap = context.get("scan_cap_usd", settings.SCAN_SPEND_CAP_USD)
            if est > scan_cap:
                return PreflightResult.stop(
                    f"Estimated scan cost ${est:.4f} exceeds cap ${scan_cap:.2f}"
                )

        if operation == "route_to_agent":
            target = context.get("target_agent")
            if target not in self.does_not_own and target not in [
                "resume_agent", "scrape_agent", "nlp_agent",
                "displacement_agent", "gap_agent", "report_agent",
            ]:
                return PreflightResult.stop(f"Unknown agent: {target}")

        return PreflightResult.green()

    def validate_output(self, output, source_text: str = "") -> ValidationResult:
        valid, errors = schema_validator.validate(output, self.output_schema)
        if not valid:
            return ValidationResult.fail(*errors)
        return ValidationResult.ok()
