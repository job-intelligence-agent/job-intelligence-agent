from agents.base_agent import BaseAgent


class NlpAgent(BaseAgent):
    agent_name = "nlp"

    async def run(self, jobs: list) -> list:
        check = self.preflight("extract", {"taxonomy_loaded": True})
        if not check.get("go"):
            raise RuntimeError(check.get("reason"))
        # TODO: spaCy entity extraction + synonym resolution + frequency scoring
        skills = []
        return skills
