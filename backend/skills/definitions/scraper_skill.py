from skills.base_skill import BaseSkill, PreflightResult, ValidationResult
from skills.validators import schema_validator


class ScraperSkill(BaseSkill):
    name = "scraper"

    MAX_RETRIES = 5
    BACKOFF_BASE = 2  # exponential: 2^n seconds, max ~32s

    # ------------------------------------------------------------------
    # Section 1 — Responsibility manifest
    # ------------------------------------------------------------------

    @property
    def owns(self) -> list[str]:
        return [
            "fetching raw job listings from all configured sources",
            "stealth layer management (fingerprint rotation, pacing, headers)",
            "block detection and exponential backoff",
            "routing away from blocked sources without aborting the scan",
            "robots.txt compliance check before first request per source",
            "honeypot link detection",
        ]

    @property
    def does_not_own(self) -> list[str]:
        return [
            "deduplication (→ deduplicator service)",
            "NLP extraction from job text (→ nlp_agent)",
            "any LLM calls (scrapers never call LLM directly)",
            "storing parsed requirements (→ nlp_agent)",
        ]

    # ------------------------------------------------------------------
    # Section 2 — Risk register
    # ------------------------------------------------------------------

    @property
    def risk_register(self) -> list[dict]:
        return [
            {
                "risk": "IP block / 403 response",
                "severity": "high",
                "handler": "Exponential backoff (2^n seconds, max 5 retries). "
                           "Rotate fingerprint between retries. "
                           "After max retries: mark source blocked, route to next source.",
            },
            {
                "risk": "CAPTCHA wall detected",
                "severity": "high",
                "handler": "Immediate stop for that source. Never attempt CAPTCHA bypass. "
                           "Log event, mark source blocked, continue with other sources.",
            },
            {
                "risk": "Honeypot link detected",
                "severity": "high",
                "handler": "Abort current session for that source immediately. "
                           "Do not follow. Rotate fingerprint. Log detection.",
            },
            {
                "risk": "DOM structure changed (Playwright selector fails)",
                "severity": "medium",
                "handler": "Log selector failure with source and URL. "
                           "Fall back to text extraction if possible. "
                           "Mark source as degraded in checkpoint.",
            },
            {
                "risk": "Rate limit hit (429 response)",
                "severity": "medium",
                "handler": "Respect Retry-After header if present. "
                           "Otherwise backoff 60s minimum. Rotate fingerprint.",
            },
            {
                "risk": "Stale listing (job closed but still indexed)",
                "severity": "low",
                "handler": "Content-hash check catches duplicates from prior scans. "
                           "Recency filter deprioritises old listings.",
            },
        ]

    # ------------------------------------------------------------------
    # Section 3 — Stealth and ethics protocol
    # ------------------------------------------------------------------

    STEALTH_PROTOCOL = {
        "max_requests_per_minute_per_source": 4,
        "min_delay_seconds": 0.8,
        "gaussian_mean_short": 1.2,
        "gaussian_std_short": 0.4,
        "gaussian_mean_long": 3.5,
        "gaussian_std_long": 1.1,
        "reading_pause_probability": 0.03,
        "reading_pause_range_seconds": (8, 15),
        "robots_txt_check": True,
        "honeypot_detection": True,
        "max_retries": MAX_RETRIES,
        "backoff_base_seconds": BACKOFF_BASE,
        "backoff_max_seconds": 32,
        "never_hammer_blocked_source": True,
    }

    # ------------------------------------------------------------------
    # Section 4 — Output contract
    # ------------------------------------------------------------------

    @property
    def output_schema(self) -> dict:
        return {
            "title": {"type": str, "required": True, "non_empty": True},
            "company": {"type": str, "required": True, "non_empty": True},
            "description": {"type": str, "required": True, "non_empty": True},
            "apply_url": {"type": str, "required": True},
            "source": {"type": str, "required": True, "non_empty": True},
            "posted_at": {"type": str, "required": False},
            "location": {"type": str, "required": False},
            "salary_raw": {"type": str, "required": False},
        }

    # ------------------------------------------------------------------
    # Section 5 — Confidence thresholds
    # ------------------------------------------------------------------

    @property
    def confidence_thresholds(self) -> dict[str, float]:
        return {
            "title": 1.0,
            "company": 1.0,
            "description": 1.0,
            "apply_url": 0.9,
        }

    # ------------------------------------------------------------------
    # Section 3 (runtime) — Preflight
    # ------------------------------------------------------------------

    def preflight_check(self, operation: str, context: dict) -> PreflightResult:
        if context.get("source_blocked"):
            return PreflightResult.stop(
                f"Source '{context.get('source')}' is blocked — route to next source"
            )
        retries = context.get("retry_count", 0)
        if retries >= self.MAX_RETRIES:
            return PreflightResult.stop(
                f"Max retries ({self.MAX_RETRIES}) exceeded for '{context.get('source')}'"
            )
        if context.get("captcha_detected"):
            return PreflightResult.stop(
                "CAPTCHA detected — never attempt bypass, mark source blocked"
            )
        if context.get("honeypot_detected"):
            return PreflightResult.stop(
                "Honeypot detected — aborting session for this source"
            )
        if operation == "scrape" and not context.get("fingerprint_ready"):
            return PreflightResult.warn("No fingerprint loaded — using default")
        return PreflightResult.green()

    def validate_output(self, output, source_text: str = "") -> ValidationResult:
        if not isinstance(output, list):
            return ValidationResult.fail("Scraper output must be a list of job dicts")
        errors = []
        for i, job in enumerate(output):
            valid, errs = schema_validator.validate(job, self.output_schema)
            if not valid:
                errors.extend([f"Job[{i}]: {e}" for e in errs])
        if errors:
            return ValidationResult.fail(*errors)
        return ValidationResult.ok()
