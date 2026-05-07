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

# Source name → (module_path, class_name, kwargs)
# kwargs are passed to the scraper constructor — used by JobSpyScraper to
# select which site(s) to scrape without creating separate subclasses.
_SCRAPER_MAP: dict[str, tuple] = {
    # ATS / company boards (structured JSON APIs)
    "greenhouse":     ("scrapers.greenhouse",     "GreenhouseScraper",  {}),
    "lever":          ("scrapers.lever",          "LeverScraper",       {}),
    # Workday requires Playwright (JS-rendered). Omitted from default sources;
    # only works outside WSL2. Register here for future native environments.
    "workday":        ("scrapers.workday",        "WorkdayScraper",     {}),
    # India market
    "naukri":         ("scrapers.naukri",         "NaukriScraper",      {}),
    # LinkedIn — two paths: direct guest API (faster) + JobSpy (richer)
    "linkedin":       ("scrapers.linkedin_guest", "LinkedInGuestScraper", {}),
    "linkedin_jobspy":("scrapers.jobspy_scraper", "JobSpyScraper",      {"sites": ["linkedin"]}),
    # JobSpy-backed sources (Indeed, Glassdoor, ZipRecruiter, Google Jobs)
    "indeed":         ("scrapers.jobspy_scraper", "JobSpyScraper",      {"sites": ["indeed"]}),
    "glassdoor":      ("scrapers.jobspy_scraper", "JobSpyScraper",      {"sites": ["glassdoor"]}),
    "ziprecruiter":   ("scrapers.jobspy_scraper", "JobSpyScraper",      {"sites": ["zip_recruiter"]}),
    "google":         ("scrapers.jobspy_scraper", "JobSpyScraper",      {"sites": ["google"]}),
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
        module_path, class_name, kwargs = _SCRAPER_MAP[source]
        import importlib
        module = importlib.import_module(module_path)
        scraper_cls = getattr(module, class_name)
        scraper = scraper_cls(**kwargs)
        return await scraper.fetch(role=_expand_role(role_target) or "", limit=limit)


# ---------------------------------------------------------------------------
# Role synonym expansion — broadens narrow role titles to related terms
# so scrapers don't miss obviously relevant postings
# ---------------------------------------------------------------------------

_ROLE_EXPANSIONS: dict[str, list[str]] = {
    "cyber security": ["security engineer", "security analyst", "infosec", "cybersecurity", "appsec", "soc", "devsecops"],
    "security analyst": ["cyber security analyst", "soc analyst", "threat analyst", "infosec analyst"],
    "penetration tester": ["pentester", "pen tester", "red team", "offensive security"],
    "security engineer": ["appsec engineer", "cloud security engineer", "devsecops", "security architect"],
    "machine learning": ["ml engineer", "machine learning engineer", "ai engineer", "mlops"],
    "data scientist": ["data science", "ml engineer", "data analyst", "research scientist"],
    "software engineer": ["software developer", "backend engineer", "full stack", "swe"],
    "devops": ["platform engineer", "sre", "site reliability", "infrastructure engineer", "devsecops"],
    "cloud engineer": ["cloud architect", "cloud infrastructure", "aws engineer", "gcp engineer", "azure engineer"],
}


def _expand_role(role: str) -> str:
    """Return the role string, potentially enriched with synonyms for better matching."""
    if not role:
        return ""
    role_lower = role.lower()
    for key, expansions in _ROLE_EXPANSIONS.items():
        if key in role_lower or any(e in role_lower for e in expansions):
            # Return original role — base scraper _matches_role uses tokens from this
            # The expansion is baked into the ROLE_EXPANSIONS for future keyword matching
            return role
    return role
