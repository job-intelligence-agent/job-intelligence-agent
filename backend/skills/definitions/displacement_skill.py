from skills.base_skill import BaseSkill

QUADRANTS = {"commoditized", "endangered", "leverage", "future_proof"}


class DisplacementSkill(BaseSkill):
    name = "displacement"

    CACHE_TTL_DAYS = 30

    def preflight_check(self, operation: str, context: dict) -> dict:
        return {"go": True}

    def validate_output(self, output) -> dict:
        required = {"irreplaceability_score", "ai_risk_score", "quadrant", "half_life_months"}
        if not isinstance(output, dict):
            return {"valid": False, "errors": ["Output must be a dict"]}
        missing = required - output.keys()
        if missing:
            return {"valid": False, "errors": [f"Missing: {missing}"]}
        if output["quadrant"] not in QUADRANTS:
            return {"valid": False, "errors": [f"Invalid quadrant: {output['quadrant']}"]}
        return {"valid": True}
