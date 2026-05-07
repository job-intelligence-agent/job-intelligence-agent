"""
Greenhouse scraper — public JSON API, no Playwright required.
Endpoint: https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true

Architecture note
-----------------
The Greenhouse public API does not expose a cross-company search endpoint.
Companies are queried per-token. To approximate dynamic discovery, this
scraper loads its company catalog from `taxonomy/greenhouse_boards.json`
(no longer hardcoded in Python), prefilters by the user's professional
domain when one is supplied, and fans out concurrently to all selected
companies. Companies that 404 or return empty are negatively cached for
24h so subsequent scans don't waste bandwidth.

Recency-first: jobs posted within 72h are prioritised; older jobs only
backfill if the fresh count falls below the tier limit.
"""
import asyncio
import json
from datetime import datetime, timezone, timedelta
from typing import Optional

from scrapers.base import BaseScraper
from scrapers.board_catalog import load_catalog, select_companies, mark_dead

API_BASE = "https://boards-api.greenhouse.io/v1/boards"
RECENCY_HOURS = 72
CATALOG_FILE = "greenhouse_boards.json"
CATALOG_NAME = "greenhouse"

# Concurrency cap — high enough for fast scans, low enough to avoid rate-limits.
_MAX_CONCURRENT_FETCHES = 8


class GreenhouseScraper(BaseScraper):
    source_name = "greenhouse"

    def __init__(
        self,
        user_domain: Optional[str] = None,
        company_tokens: Optional[dict[str, str]] = None,
    ):
        super().__init__()
        self._user_domain = user_domain
        if company_tokens is not None:
            # Test/inject path — bypass catalog loading
            self._tokens = company_tokens
        else:
            catalog = load_catalog(CATALOG_FILE)
            self._tokens = select_companies(catalog, user_domain, CATALOG_NAME)

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    async def fetch(self, role: str, limit: int) -> list[dict]:
        """
        Fetch up to `limit` jobs matching `role` across selected companies.
        Domain-aware pre-filtering happens at construction time; here we
        just fan out concurrently and merge fresh-first.
        """
        self._rotate_fingerprint()

        if not self._tokens:
            self.logger.warning(
                "no_companies_for_domain",
                source=self.source_name,
                domain=self._user_domain,
            )
            return []

        # Per-company cap. Previous formula `max(2, min(5, limit // tokens))`
        # collapsed to 2 at any reasonable limit (since tokens >> limit).
        # New formula scales with limit so deep scans actually pull more
        # jobs per company without losing the diversity goal.
        # At limit=15 (quick): cap=3, at limit=40 (standard): cap=5,
        # at limit=100 (deep, cumulative): cap=10.
        per_company_cap = max(3, min(10, limit // 8))

        # Fan out concurrently across the selected companies.
        sem = asyncio.Semaphore(_MAX_CONCURRENT_FETCHES)

        async def _bounded(company: str, token: str) -> list[dict]:
            async with sem:
                try:
                    return await self._fetch_company(token, company, role)
                except RuntimeError as e:
                    self.logger.warning(
                        "company_skipped",
                        source=self.source_name,
                        company=company,
                        token=token,
                        reason=str(e),
                    )
                    # 404 / unresolved tokens get negatively cached
                    if "404" in str(e) or "no jobs" in str(e).lower():
                        mark_dead(CATALOG_NAME, token)
                    return []

        tasks = [_bounded(c, t) for c, t in self._tokens.items()]
        results_per_company = await asyncio.gather(*tasks, return_exceptions=False)

        cutoff = datetime.now(timezone.utc) - timedelta(hours=RECENCY_HOURS)
        fresh: list[dict] = []
        backfill: list[dict] = []

        for company_jobs in results_per_company:
            company_fresh = 0
            company_backfill = 0
            for job in company_jobs:
                posted = _parse_posted_at(job.get("posted_at"))
                if posted and posted >= cutoff:
                    if company_fresh < per_company_cap:
                        fresh.append(job)
                        company_fresh += 1
                else:
                    if company_backfill < per_company_cap:
                        backfill.append(job)
                        company_backfill += 1

        results = fresh[:limit]
        if len(results) < limit:
            results += backfill[: limit - len(results)]

        self._jobs_fetched = len(results)
        self.logger.info(
            "fetch_complete",
            source=self.source_name,
            role=role,
            limit=limit,
            companies_queried=len(self._tokens),
            user_domain=self._user_domain,
            per_company_cap=per_company_cap,
            fresh=len(fresh),
            backfill_used=max(0, len(results) - len(fresh[:limit])),
            total=len(results),
        )
        return results[:limit]

    # ------------------------------------------------------------------
    # Per-company fetch
    # ------------------------------------------------------------------

    async def _fetch_company(
        self, token: str, company: str, role: str
    ) -> list[dict]:
        url = f"{API_BASE}/{token}/jobs"
        params = {"content": "true"}

        _, body, _ = await self._get(
            url,
            params=params,
            api_call=True,
            origin="https://boards.greenhouse.io",
        )

        try:
            data = json.loads(body)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Invalid JSON from {company} Greenhouse: {e}")

        raw_jobs = data.get("jobs", [])
        if not raw_jobs:
            # Treat as transient empty — don't mark dead until repeated
            self.logger.debug(
                "company_empty", source=self.source_name, company=company
            )
            return []

        matched = []
        for raw in raw_jobs:
            title = raw.get("title", "")
            description_html = raw.get("content", "")
            description_text = self._normalise_job(
                title, company, description_html, "", self.source_name
            )["description"]

            if not self._matches_role(title, description_text, role):
                continue

            location_data = raw.get("location", {})
            location = (
                location_data.get("name")
                if isinstance(location_data, dict)
                else None
            )
            apply_url = raw.get("absolute_url", "")
            posted_at = raw.get("updated_at") or raw.get("created_at")
            external_id = raw.get("id")

            matched.append(self._normalise_job(
                title=title,
                company=company,
                description_html=description_html,
                apply_url=apply_url,
                source=self.source_name,
                location=location,
                posted_at=posted_at,
                external_id=external_id,
            ))

        self.logger.info(
            "company_scraped",
            source=self.source_name,
            company=company,
            token=token,
            total_jobs=len(raw_jobs),
            matched=len(matched),
            role=role,
        )
        return matched


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_posted_at(posted_str: Optional[str]) -> Optional[datetime]:
    if not posted_str:
        return None
    try:
        dt = datetime.fromisoformat(posted_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, TypeError):
        return None
