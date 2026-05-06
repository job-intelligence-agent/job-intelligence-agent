"""
Skill registry — loads skill definitions by agent name.
If a skill fails to load, the agent hard-stops. No skill = no work.
This is non-negotiable per the architecture contract.
"""
from importlib import import_module
from skills.base_skill import BaseSkill
from services.logger import get_logger

logger = get_logger("skill_registry")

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
        """
        Load and instantiate the skill for the given agent.
        Raises RuntimeError on any failure — agents must not start without a skill.
        """
        path = _SKILL_MAP.get(agent_name)
        if not path:
            raise RuntimeError(
                f"[SkillRegistry] No skill registered for agent '{agent_name}'. "
                f"Known agents: {list(_SKILL_MAP.keys())}"
            )

        try:
            module_path, class_name = path.rsplit(".", 1)
            module = import_module(module_path)
            skill_class = getattr(module, class_name)
            instance = skill_class()
        except (ImportError, AttributeError, TypeError) as e:
            logger.error(
                "skill_load_failed",
                agent_name=agent_name,
                path=path,
                error=str(e),
            )
            raise RuntimeError(
                f"[SkillRegistry] Failed to load skill for '{agent_name}': {e}"
            ) from e

        logger.info("skill_loaded", agent_name=agent_name, skill=instance.name)
        return instance

    @staticmethod
    def available() -> list[str]:
        return list(_SKILL_MAP.keys())
