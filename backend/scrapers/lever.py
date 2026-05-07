"""
Lever scraper — public JSON API, no Playwright required.
Endpoint: https://api.lever.co/v0/postings/{slug}?mode=json

Lever returns a flat JSON array (not wrapped like Greenhouse).
createdAt field is milliseconds since epoch (not ISO string).
Recency-first: jobs < 72h old prioritised, backfill from older.
"""
import json
from datetime import datetime, timezone, timedelta
from typing import Optional

from scrapers.base import BaseScraper

API_BASE = "https://api.lever.co/v0/postings"
RECENCY_HOURS = 72

# ---------------------------------------------------------------------------
# Company → Lever slug mapping
# Slugs verified against Lever API (200 + non-empty response).
# Lever slugs = lowercased company name, hyphens for spaces.
# Netflix/Plaid/Atlassian are kept but return [] — companies still use Lever
# but have no open roles; they'll be skipped at runtime.
# ---------------------------------------------------------------------------

COMPANY_SLUGS: dict[str, str] = {
    # Security / Identity
    "Palantir":      "palantir",       # 31 security roles
    "Saviynt":       "saviynt",        # 86 identity/security roles
    "JumpCloud":     "jumpcloud",      # IAM/directory
    # Cloud / Infrastructure
    "Scaleway":      "scaleway",
    "Neon":          "neon",
    "Alloy":         "alloy",          # fintech/compliance
    # AI / Data
    "Mistral AI":    "mistral",
    # Productivity / Observability
    "LogRocket":     "logrocket",
    "Cloudinary":    "cloudinary",
    # Other tech
    "Spotify":       "spotify",
    "Zoox":          "zoox",
    "Binance":       "binance",
    "100ms":         "100ms",
    "Plivo":         "plivo",
    # Legacy — kept for backfill; return [] when company has no open roles
    "Netflix":       "netflix",
    "Plaid":         "plaid",
    "Atlassian":     "atlassian",
}


class LeverScraper(BaseScraper):
    source_name = "lever"

    def __init__(self, company_slugs: Optional[dict[str, str]] = None):
        super().__init__()
        self._slugs = company_slugs or COMPANY_SLUGS

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    async def fetch(self, role: str, limit: int) -> list[dict]:
        """
        Fetch up to `limit` jobs matching `role` across configured companies.
        Fresh jobs (< 72h) prioritised; backfill from older if needed.
        """
        self._rotate_fingerprint()
        fresh: list[dict] = []
        backfill: list[dict] = []
        cutoff = datetime.now(timezone.utc) - timedelta(hours=RECENCY_HOURS)

        for company, slug in self._slugs.items():
            if len(fresh) >= limit:
                break

            try:
                company_jobs = await self._fetch_company(slug, company, role)
            except RuntimeError as e:
                self.logger.warning(
                    "company_skipped",
                    source=self.source_name,
                    company=company,
                    slug=slug,
                    reason=str(e),
                )
                continue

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
            # Some companies return {"data": [...]}
            if isinstance(raw_jobs, dict) and "data" in raw_jobs:
                raw_jobs = raw_jobs["data"]
            else:
                raise RuntimeError(
                    f"Unexpected Lever response shape for {company}: "
                    f"{type(raw_jobs).__name__}"
                )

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
                or categories.get("allLocations", [None])[0]
                if isinstance(categories.get("allLocations"), list)
                else categories.get("location")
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
    """
    Lever jobs split content across multiple fields.
    Combine them into one description for NLP extraction.
    """
    parts = []

    description = raw.get("description", "")
    if description:
        parts.append(description)

    # 'lists' contains structured requirement sections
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
    """Convert millisecond epoch timestamp to ISO 8601 string."""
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
