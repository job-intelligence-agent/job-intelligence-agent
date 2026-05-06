from importlib import import_module
from skills.base_skill import BaseSkill

_SKILL_MAP = {
    "orchestrator": "skills.definitions.orchestrator_skill.OrchestratorSkill",
    "resume": "skills.definitions.resume_skill.ResumeSkill",
    "scraper": "skills.definitions.scraper_skill.ScraperSkill",
    "nlp": "skills.definitions.nlp_skill.NlpSkill",
    "displacement": "skills.definitions.displacement_skill.DisplacementSkill",
    "gap": "skills.definitions.gap_skill.GapSkill",
    "report": "skills.definitions.report_skill.ReportSkill",
}


class SkillRegistry:
    @staticmethod
    def load(agent_name: str) -> BaseSkill:
        path = _SKILL_MAP.get(agent_name)
        if not path:
            raise RuntimeError(f"No skill registered for agent '{agent_name}'")
        module_path, class_name = path.rsplit(".", 1)
        module = import_module(module_path)
        skill_class = getattr(module, class_name)
        return skill_class()
