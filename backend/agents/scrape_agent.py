from agents.base_agent import BaseAgent


class ScrapeAgent(BaseAgent):
    agent_name = "scraper"

    async def run(self, sources: list, tier: int, role_target: str) -> list:
        check = self.preflight("scrape", {"source_blocked": False, "retry_count": 0})
        if not check.get("go"):
            raise RuntimeError(check.get("reason"))
        # TODO: dispatch to individual scrapers per source
        jobs = []
        return jobs
