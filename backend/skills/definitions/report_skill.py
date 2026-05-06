from skills.base_skill import BaseSkill


class ReportSkill(BaseSkill):
    name = "report"

    def preflight_check(self, operation: str, context: dict) -> dict:
        required_inputs = ["frequency_data", "displacement_data", "gap_data"]
        missing = [k for k in required_inputs if not context.get(k)]
        if missing:
            return {"go": "caution", "note": f"Report missing inputs: {missing}"}
        return {"go": True}

    def validate_output(self, output) -> dict:
        if not isinstance(output, dict):
            return {"valid": False, "errors": ["Report output must be a dict"]}
        return {"valid": True}
