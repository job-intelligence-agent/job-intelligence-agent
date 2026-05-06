from agents.base_agent import BaseAgent


class ResumeAgent(BaseAgent):
    agent_name = "resume"

    async def run(self, raw_text: str, file_hash: str, db) -> dict:
        from services.pii_scrubber import scrub
        scrubbed = scrub(raw_text)
        check = self.preflight("parse", {"pii_scrubbed": True})
        if not check.get("go"):
            raise RuntimeError(check.get("reason"))
        # TODO: call LLM via OpenRouter to extract structured profile
        profile = {}
        validation = self.validate(profile)
        if not validation.get("valid"):
            raise ValueError(f"Resume parse failed validation: {validation['errors']}")
        return profile
