"""
Scrape Agent — dispatches to individual scrapers by source name.

Runs all requested sources concurrently (asyncio.gather), collecting results.
Each source failure is isolated — one blocked source does not abort the scan.
Returns a flat list of raw job dicts ready for dedup + normalisation.
"""
import asyncio
from typing import Optional

from agents.base_agent import BaseAgent
from services.logger import get_logger, timed_operation

logger = get_logger("scrape_agent")

# Source name → scraper class import path
_SCRAPER_MAP = {
    "greenhouse": ("scrapers.greenhouse", "GreenhouseScraper"),
    "lever":      ("scrapers.lever",      "LeverScraper"),
    "indeed":     ("scrapers.indeed",     "IndeedScraper"),
    "naukri":     ("scrapers.naukri",     "NaukriScraper"),
    "workday":    ("scrapers.workday",    "WorkdayScraper"),
}


class ScrapeAgent(BaseAgent):
    agent_name = "scraper"

    def __init__(self):
        super().__init__()
        self.logger = get_logger("scrape_agent")

    async def run(
        self,
        sources: list[str],
        tier: int,
        role_target: str = "",
    ) -> list[dict]:
        """
        Scrape up to `tier` jobs total across all requested sources.
        Each source gets an equal share: tier // len(sources), minimum 5.

        Returns flat list of raw job dicts.
        """
        self.preflight("scrape", {"source_blocked": False, "retry_count": 0})

        if not sources:
            self.logger.warning("no_sources_configured")
            return []

        per_source_limit = max(5, tier // len(sources))
        self.logger.info(
            "scrape_started",
            sources=sources,
            tier=tier,
            per_source_limit=per_source_limit,
            role=role_target,
        )

        with timed_operation(self.logger, "scraper", "run", tier=tier):
            tasks = [
                self._scrape_source(source, per_source_limit, role_target)
                for source in sources
                if source in _SCRAPER_MAP
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        all_jobs: list[dict] = []
        for source, result in zip(sources, results):
            if isinstance(result, Exception):
                self.logger.warning(
                    "source_failed",
                    source=source,
                    error=str(result),
                )
            elif isinstance(result, list):
                self.logger.info(
                    "source_done",
                    source=source,
                    count=len(result),
                )
                all_jobs.extend(result)

        self.logger.info("scrape_complete", total_jobs=len(all_jobs))
        return all_jobs

    async def _scrape_source(
        self,
        source: str,
        limit: int,
        role_target: str,
    ) -> list[dict]:
        """Instantiate the appropriate scraper and run it."""
        module_path, class_name = _SCRAPER_MAP[source]
        import importlib
        module = importlib.import_module(module_path)
        scraper_cls = getattr(module, class_name)
        scraper = scraper_cls()
        return await scraper.fetch(role=role_target or "software engineer", limit=limit)
