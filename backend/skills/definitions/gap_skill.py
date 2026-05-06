from skills.base_skill import BaseSkill


class GapSkill(BaseSkill):
    name = "gap"

    def preflight_check(self, operation: str, context: dict) -> dict:
        if not context.get("resume_profile"):
            return {"go": False, "reason": "Resume profile required for gap analysis"}
        if not context.get("skill_frequencies"):
            return {"go": False, "reason": "Skill frequency data required for gap analysis"}
        return {"go": True}

    def validate_output(self, output) -> dict:
        if not isinstance(output, dict):
            return {"valid": False, "errors": ["Output must be a dict"]}
        required = {"strengths", "gaps"}
        missing = required - output.keys()
        if missing:
            return {"valid": False, "errors": [f"Missing: {missing}"]}
        return {"valid": True}
