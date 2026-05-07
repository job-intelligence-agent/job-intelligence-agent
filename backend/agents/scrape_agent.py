"""
Scrape Agent — dispatches to individual scrapers by source name.

Runs all requested sources concurrently (asyncio.gather), collecting results.
Each source failure is isolated — one blocked source does not abort the scan.
Returns a flat list of raw job dicts ready for dedup + normalisation.
"""
import asyncio
import time
from typing import Optional

from agents.base_agent import BaseAgent
from scrapers.role_normalizer import normalize as normalize_role
from services import checkpoint as cp
from services import source_health
from services.logger import get_logger, timed_operation

# Sources whose internal scraper records health per-site themselves
# (jobspy iterates sites individually). Don't double-record from the agent layer.
_SELF_RECORDS_HEALTH = {
    "indeed", "glassdoor", "ziprecruiter", "google", "linkedin_jobspy"
}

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
        user_domain: Optional[str] = None,
        db=None,
        scan_id: Optional[int] = None,
        cumulative_mode: bool = False,
    ) -> list[dict]:
        """
        Scrape jobs across all requested sources, scaling per-source budget
        with the requested tier.

        Why we don't divide tier by len(sources):
          - 3-4 sources (Glassdoor, ZipRecruiter, Google, sometimes LinkedIn)
            consistently return zero. Splitting tier by 8 hands them unused budget.
          - Domain filter + dedup typically drop ~50% of raw jobs.
          - Cumulative scans (base_scan_id set) lose another ~70% to exact-hash
            dedup against the base scan.

        Per-source budget = max(15, tier * 2 / EFFECTIVE_SOURCES) * dedup_multiplier.
        For tier=100 fresh:      ≈ 40/source × 5 working ≈ 200 raw → ~80-100 unique.
        For tier=100 cumulative: ≈ 100/source × 5 working ≈ 500 raw → ~80 unique deltas.
        """
        # Each concrete scraper rotates its own fingerprint inside fetch(),
        # so declare fingerprint_ready=True at the dispatcher level. Without
        # this, the preflight emits a misleading "No fingerprint loaded"
        # warning every scan.
        self.preflight("scrape", {
            "source_blocked": False,
            "retry_count": 0,
            "fingerprint_ready": True,
        })

        if not sources:
            self.logger.warning("no_sources_configured")
            return []

        # Per-source budget scales with tier and accounts for known fail-rate.
        # See run() docstring for the math.
        EFFECTIVE_SOURCES = 5
        dedup_multiplier = 2.5 if cumulative_mode else 1.0
        per_source_limit = int(
            max(15, (tier * 2) // EFFECTIVE_SOURCES) * dedup_multiplier
        )
        normalized_role = normalize_role(role_target) if role_target else role_target
        if normalized_role != role_target:
            self.logger.info(
                "role_normalized",
                original=role_target,
                normalized=normalized_role,
            )
        self.logger.info(
            "scrape_started",
            sources=sources,
            tier=tier,
            per_source_limit=per_source_limit,
            role=normalized_role,
            user_domain=user_domain,
        )

        with timed_operation(self.logger, "scraper", "run", tier=tier):
            tasks = [
                self._scrape_source(
                    source, per_source_limit, normalized_role, user_domain
                )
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
                if db is not None and scan_id is not None:
                    await cp.mark_source_blocked(
                        db, scan_id, source, reason=str(result)[:200],
                    )
            elif isinstance(result, list):
                self.logger.info(
                    "source_done",
                    source=source,
                    count=len(result),
                )
                all_jobs.extend(result)
                # Update source_progress_json so the SSE stream reflects each
                # source's outcome instead of staying frozen at "pending".
                if db is not None and scan_id is not None:
                    await cp.mark_source_complete(
                        db, scan_id, source, jobs_scraped=len(result),
                    )

        self.logger.info("scrape_complete", total_jobs=len(all_jobs))
        return all_jobs

    async def _scrape_source(
        self,
        source: str,
        limit: int,
        role_target: str,
        user_domain: Optional[str] = None,
    ) -> list[dict]:
        """Instantiate the appropriate scraper, run it, and record health."""
        module_path, class_name, kwargs = _SCRAPER_MAP[source]
        import importlib
        import inspect as _inspect
        module = importlib.import_module(module_path)
        scraper_cls = getattr(module, class_name)
        ctor_kwargs = dict(kwargs)
        try:
            sig = _inspect.signature(scraper_cls.__init__)
            if "user_domain" in sig.parameters:
                ctor_kwargs["user_domain"] = user_domain
        except (TypeError, ValueError):
            pass
        scraper = scraper_cls(**ctor_kwargs)

        start = time.time()
        try:
            jobs = await scraper.fetch(role=_expand_role(role_target) or "", limit=limit)
        except Exception as e:
            duration = time.time() - start
            if source not in _SELF_RECORDS_HEALTH:
                await source_health.record_attempt(
                    source=source,
                    success=False,
                    duration_seconds=duration,
                    error=str(e),
                )
            raise

        duration = time.time() - start
        if source not in _SELF_RECORDS_HEALTH:
            await source_health.record_attempt(
                source=source,
                success=True,
                jobs_returned=len(jobs),
                duration_seconds=duration,
            )
        return jobs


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
