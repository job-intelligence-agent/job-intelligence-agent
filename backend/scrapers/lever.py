"""
Lever scraper — public JSON API, no Playwright required.
Endpoint: https://api.lever.co/v0/postings/{slug}?mode=json

Architecture note
-----------------
Like Greenhouse, the Lever public API is per-company. There is no
cross-company global search. Companies are loaded from
`taxonomy/lever_boards.json` (no longer hardcoded), prefiltered by user
domain, and fanned out concurrently. Companies that 404 / return empty
are negatively cached for 24h.

Lever returns a flat JSON array (not wrapped like Greenhouse).
createdAt is milliseconds since epoch, not ISO.
"""
import asyncio
import json
from datetime import datetime, timezone, timedelta
from typing import Optional

from scrapers.base import BaseScraper
from scrapers.board_catalog import load_catalog, select_companies, mark_dead

API_BASE = "https://api.lever.co/v0/postings"
RECENCY_HOURS = 72
CATALOG_FILE = "lever_boards.json"
CATALOG_NAME = "lever"

_MAX_CONCURRENT_FETCHES = 8


class LeverScraper(BaseScraper):
    source_name = "lever"

    def __init__(
        self,
        user_domain: Optional[str] = None,
        company_slugs: Optional[dict[str, str]] = None,
    ):
        super().__init__()
        self._user_domain = user_domain
        if company_slugs is not None:
            self._slugs = company_slugs
        else:
            catalog = load_catalog(CATALOG_FILE)
            self._slugs = select_companies(catalog, user_domain, CATALOG_NAME)

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    async def fetch(self, role: str, limit: int) -> list[dict]:
        self._rotate_fingerprint()

        if not self._slugs:
            self.logger.warning(
                "no_companies_for_domain",
                source=self.source_name,
                domain=self._user_domain,
            )
            return []

        sem = asyncio.Semaphore(_MAX_CONCURRENT_FETCHES)

        async def _bounded(company: str, slug: str) -> list[dict]:
            async with sem:
                try:
                    return await self._fetch_company(slug, company, role)
                except RuntimeError as e:
                    self.logger.warning(
                        "company_skipped",
                        source=self.source_name,
                        company=company,
                        slug=slug,
                        reason=str(e),
                    )
                    if "404" in str(e) or "no jobs" in str(e).lower():
                        mark_dead(CATALOG_NAME, slug)
                    return []

        tasks = [_bounded(c, s) for c, s in self._slugs.items()]
        results_per_company = await asyncio.gather(*tasks, return_exceptions=False)

        cutoff = datetime.now(timezone.utc) - timedelta(hours=RECENCY_HOURS)
        fresh: list[dict] = []
        backfill: list[dict] = []

        for company_jobs in results_per_company:
            for job in company_jobs:
                posted = _parse_posted_at(job.get("posted_at"))
                if posted and posted >= cutoff:
                    fresh.append(job)
                else:
                    backfill.append(job)

        results = fresh[:limit]
        if len(results) < limit:
            results += backfill[: limit - len(results)]

        self._jobs_fetched = len(results)
        self.logger.info(
            "fetch_complete",
            source=self.source_name,
            role=role,
            limit=limit,
            companies_queried=len(self._slugs),
            user_domain=self._user_domain,
            fresh=len(fresh),
            backfill_used=max(0, len(results) - len(fresh[:limit])),
            total=len(results),
        )
        return results

    # ------------------------------------------------------------------
    # Per-company fetch
    # ------------------------------------------------------------------

    async def _fetch_company(
        self, slug: str, company: str, role: str
    ) -> list[dict]:
        url = f"{API_BASE}/{slug}"
        params = {"mode": "json", "limit": "500"}

        _, body, _ = await self._get(
            url,
            params=params,
            api_call=True,
            origin="https://jobs.lever.co",
        )

        try:
            raw_jobs = json.loads(body)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Invalid JSON from {company} Lever: {e}")

        if not isinstance(raw_jobs, list):
            if isinstance(raw_jobs, dict) and "data" in raw_jobs:
                raw_jobs = raw_jobs["data"]
            else:
                raise RuntimeError(
                    f"Unexpected Lever response shape for {company}: "
                    f"{type(raw_jobs).__name__}"
                )

        if not raw_jobs:
            return []

        matched = []
        for raw in raw_jobs:
            title = raw.get("text", "")
            description_html = _build_description_html(raw)
            description_text = self._normalise_job(
                title, company, description_html, "", self.source_name
            )["description"]

            if not self._matches_role(title, description_text, role):
                continue

            categories = raw.get("categories", {})
            location = (
                categories.get("location")
                or (
                    categories.get("allLocations", [None])[0]
                    if isinstance(categories.get("allLocations"), list)
                    else None
                )
            )
            apply_url = raw.get("applyUrl") or raw.get("hostedUrl", "")
            created_ms = raw.get("createdAt") or raw.get("updatedAt")
            posted_at = _ms_to_iso(created_ms)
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
            slug=slug,
            total_jobs=len(raw_jobs),
            matched=len(matched),
            role=role,
        )
        return matched


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_description_html(raw: dict) -> str:
    """Lever splits content across multiple fields. Combine for NLP extraction."""
    parts = []
    description = raw.get("description", "")
    if description:
        parts.append(description)

    for section in raw.get("lists", []):
        if isinstance(section, dict):
            section_title = section.get("text", "")
            section_content = section.get("content", "")
            if section_title:
                parts.append(f"<h3>{section_title}</h3>")
            if section_content:
                parts.append(section_content)

    additional = raw.get("additional", "")
    if additional:
        parts.append(additional)

    return "\n".join(parts)


def _ms_to_iso(ms: Optional[int]) -> Optional[str]:
    if not ms:
        return None
    try:
        dt = datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc)
        return dt.isoformat()
    except (ValueError, TypeError, OSError):
        return None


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
