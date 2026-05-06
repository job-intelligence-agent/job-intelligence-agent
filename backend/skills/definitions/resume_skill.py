from skills.base_skill import BaseSkill


class ResumeSkill(BaseSkill):
    name = "resume"

    REQUIRED_FIELDS = ["title", "skills", "years_experience", "education", "companies"]

    def preflight_check(self, operation: str, context: dict) -> dict:
        if operation == "parse" and not context.get("pii_scrubbed"):
            return {"go": False, "reason": "PII must be scrubbed before LLM parse"}
        return {"go": True}

    def validate_output(self, output) -> dict:
        if not isinstance(output, dict):
            return {"valid": False, "errors": ["Output must be a dict"]}
        missing = [f for f in self.REQUIRED_FIELDS if f not in output]
        if missing:
            return {"valid": False, "errors": [f"Missing fields: {missing}"]}
        return {"valid": True}
