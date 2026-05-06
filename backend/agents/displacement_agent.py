from agents.base_agent import BaseAgent


class DisplacementAgent(BaseAgent):
    agent_name = "displacement"

    async def run(self, skills: list) -> list:
        check = self.preflight("score", {})
        if not check.get("go"):
            raise RuntimeError(check.get("reason"))
        # TODO: fire structured LLM prompt per unique skill, cache results 30 days
        scored = []
        return scored
