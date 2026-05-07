"""
Greenhouse scraper — public JSON API, no Playwright required.
Endpoint: https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true

Build and test this first — cleanest source, proves the full pipeline.
Recency-first: jobs posted within 72h prioritised. Backfill from older
listings if fresh count falls below tier threshold.
"""
import json
from datetime import datetime, timezone, timedelta
from typing import Optional

from scrapers.base import BaseScraper

API_BASE = "https://boards-api.greenhouse.io/v1/boards"
RECENCY_HOURS = 72

# ---------------------------------------------------------------------------
# Company → Greenhouse board token mapping
# Tokens verified against the public API. Expand as needed.
# ---------------------------------------------------------------------------

COMPANY_TOKENS: dict[str, str] = {
    # Pure-play security vendors — verified live on Greenhouse
    "Recorded Future": "recordedfuture",    # threat intelligence
    "Huntress": "huntress",                 # MDR / threat hunting
    "Axonius": "axonius",                   # asset security
    "Dragos": "dragos",                     # ICS/OT security
    "Bugcrowd": "bugcrowd",                 # bug bounty / pen test
    "Veracode": "veracode",                 # SAST/DAST
    "Orca Security": "orcasecurity",        # cloud security
    "Tanium": "tanium",                     # endpoint security
    "BeyondTrust": "beyondtrust",           # PAM / identity security
    "Netskope": "netskope",                 # SASE / cloud security
    "Cybereason": "cybereason",             # EDR
    "Cymulate": "cymulate",                 # BAS / red team
    # Security-adjacent tech (large appsec/infra teams) — verified live
    "Cloudflare": "cloudflare",             # network security + zero trust
    "Okta": "okta",                         # identity + access management
    "Zscaler": "zscaler",                   # zero trust / cloud proxy
    "Abnormal Security": "abnormalsecurity",# email security + AI
    "Rubrik": "rubrik",                     # data security
    "Elastic": "elastic",                   # SIEM + security analytics
    "GitLab": "gitlab",                     # devsecops
    "Datadog": "datadog",                   # observability / security monitoring
    "Databricks": "databricks",             # data + ML platform (ML security roles)
    "Stripe": "stripe",                     # fintech (large fraud/security team)
}


class GreenhouseScraper(BaseScraper):
    source_name = "greenhouse"

    def __init__(self, company_tokens: Optional[dict[str, str]] = None):
        super().__init__()
        self._tokens = company_tokens or COMPANY_TOKENS

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    async def fetch(self, role: str, limit: int) -> list[dict]:
        """
        Fetch up to `limit` jobs matching `role` across all configured companies.
        Prioritises jobs posted within the last 72 hours.
        Caps each company at max(2, limit // len(tokens)) to ensure diversity.
        """
        self._rotate_fingerprint()
        fresh: list[dict] = []
        backfill: list[dict] = []
        cutoff = datetime.now(timezone.utc) - timedelta(hours=RECENCY_HOURS)
        # Per-company cap: spread budget across companies, min 2, max 5
        per_company_cap = max(2, min(5, limit // max(1, len(self._tokens))))

        for company, token in self._tokens.items():
            if len(fresh) + len(backfill) >= limit * 2:
                break

            try:
                company_jobs = await self._fetch_company(token, company, role)
            except RuntimeError as e:
                self.logger.warning(
                    "company_skipped",
                    source=self.source_name,
                    company=company,
                    reason=str(e),
                )
                continue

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

        # Combine: fresh first, then backfill if we haven't hit limit
        results = fresh[:limit]
        if len(results) < limit:
            still_needed = limit - len(results)
            results += backfill[:still_needed]

        self._jobs_fetched = len(results)
        self.logger.info(
            "fetch_complete",
            source=self.source_name,
            role=role,
            limit=limit,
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
            origin=f"https://boards.greenhouse.io",
        )

        try:
            data = json.loads(body)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Invalid JSON from {company} Greenhouse: {e}")

        raw_jobs = data.get("jobs", [])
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
            location = location_data.get("name") if isinstance(location_data, dict) else None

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
        # Greenhouse format: "2024-01-15T10:30:00-05:00"
        dt = datetime.fromisoformat(posted_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, TypeError):
        return None
