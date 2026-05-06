from skills.base_skill import BaseSkill


class OrchestratorSkill(BaseSkill):
    name = "orchestrator"

    def preflight_check(self, operation: str, context: dict) -> dict:
        if context.get("active_scans", 0) >= 1 and operation == "start_scan":
            return {"go": False, "reason": "A scan is already in progress"}
        if context.get("spend_today_usd", 0) >= context.get("daily_cap_usd", 5.0):
            return {"go": False, "reason": "Daily spend cap reached"}
        return {"go": True}

    def validate_output(self, output) -> dict:
        if not isinstance(output, dict):
            return {"valid": False, "errors": ["Output must be a dict"]}
        return {"valid": True}
