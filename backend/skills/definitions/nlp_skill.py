from skills.base_skill import BaseSkill


class NlpSkill(BaseSkill):
    name = "nlp"

    CONFIDENCE_THRESHOLD = 0.7

    def preflight_check(self, operation: str, context: dict) -> dict:
        if operation == "extract" and not context.get("taxonomy_loaded"):
            return {"go": False, "reason": "Taxonomy must be loaded before NLP extraction"}
        return {"go": True}

    def validate_output(self, output) -> dict:
        if not isinstance(output, list):
            return {"valid": False, "errors": ["NLP output must be a list of skill dicts"]}
        required = {"canonical_name", "frequency_pct", "hard_req_pct", "nice_to_have_pct"}
        errors = []
        for i, skill in enumerate(output):
            missing = required - skill.keys()
            if missing:
                errors.append(f"Skill {i} missing: {missing}")
        return {"valid": True} if not errors else {"valid": False, "errors": errors}
