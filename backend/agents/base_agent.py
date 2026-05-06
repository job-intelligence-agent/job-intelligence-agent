from abc import ABC, abstractmethod
from skills.registry import SkillRegistry
from services.logger import get_logger


class BaseAgent(ABC):
    agent_name: str = ""

    def __init__(self):
        if not self.agent_name:
            raise RuntimeError("agent_name must be set on the subclass")
        self.skill = SkillRegistry.load(self.agent_name)
        self.logger = get_logger(self.agent_name)

    def preflight(self, operation: str, context: dict) -> dict:
        result = self.skill.preflight_check(operation, context)
        if result.get("go") is False:
            self.logger.warning("preflight_blocked", operation=operation, reason=result.get("reason"))
        return result

    def validate(self, output) -> dict:
        result = self.skill.validate_output(output)
        if not result.get("valid"):
            self.logger.error("output_validation_failed", errors=result.get("errors"))
        return result

    @abstractmethod
    async def run(self, *args, **kwargs):
        pass
