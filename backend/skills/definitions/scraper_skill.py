from skills.base_skill import BaseSkill


class ScraperSkill(BaseSkill):
    name = "scraper"

    MAX_RETRIES = 5
    BACKOFF_BASE = 2  # exponential: 2^n seconds

    def preflight_check(self, operation: str, context: dict) -> dict:
        if context.get("source_blocked"):
            return {"go": False, "reason": f"Source {context.get('source')} is temporarily blocked"}
        if context.get("retry_count", 0) >= self.MAX_RETRIES:
            return {"go": False, "reason": "Max retries exceeded — route to next source"}
        return {"go": True}

    def validate_output(self, output) -> dict:
        if not isinstance(output, list):
            return {"valid": False, "errors": ["Scraper output must be a list of job dicts"]}
        required = {"title", "company", "description", "apply_url"}
        errors = []
        for i, job in enumerate(output):
            missing = required - job.keys()
            if missing:
                errors.append(f"Job {i} missing: {missing}")
        if errors:
            return {"valid": False, "errors": errors}
        return {"valid": True}
