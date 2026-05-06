from agents.base_agent import BaseAgent


class GapAgent(BaseAgent):
    agent_name = "gap"

    async def run(self, resume_profile: dict, skill_frequencies: list) -> dict:
        check = self.preflight("analyze", {
            "resume_profile": resume_profile,
            "skill_frequencies": skill_frequencies,
        })
        if not check.get("go"):
            raise RuntimeError(check.get("reason"))
        # TODO: cross-reference resume skills vs market frequencies, generate bridge recs
        result = {"strengths": [], "gaps": []}
        return result
