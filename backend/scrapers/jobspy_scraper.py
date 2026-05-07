"""
JobSpy-based scraper — covers Indeed, Glassdoor, ZipRecruiter, Google Jobs,
and LinkedIn (via JobSpy's guest-API implementation).

JobSpy is synchronous (uses requests internally); we run it in a thread pool
via asyncio.to_thread so it never blocks the event loop.

Resilience: each site is fetched in its own try/except block so one site
failing (e.g. Indeed throwing a 429) does not abort the others. Per-site
results, durations, and errors are recorded via services.source_health
so the Admin dashboard can surface degraded sources.

Site names (passed to JobSpy's site_name param):
  "linkedin"      → LinkedIn guest API (via JobSpy)
  "indeed"        → Indeed
  "glassdoor"     → Glassdoor
  "zip_recruiter" → ZipRecruiter
  "google"        → Google Jobs
"""
import asyncio
import logging
import time
from datetime import date, datetime, timezone
from typing import Optional

from scrapers.base import BaseScraper
from services import source_health

# Silence JobSpy's verbose logging
logging.getLogger("JobSpy").setLevel(logging.WARNING)

# Map our source names → JobSpy site_name values
_SITE_ALIASES = {
    "linkedin_jobspy": "linkedin",
    "indeed":          "indeed",
    "glassdoor":       "glassdoor",
    "ziprecruiter":    "zip_recruiter",
    "google":          "google",
}

# Reverse map: JobSpy's internal name → our canonical source label.
# Used when recording per-site source-health rows.
_REVERSE_SITE_ALIASES = {
    "linkedin":      "linkedin_jobspy",
    "indeed":        "indeed",
    "glassdoor":     "glassdoor",
    "zip_recruiter": "ziprecruiter",
    "google":        "google",
}


class JobSpyScraper(BaseScraper):
    """
    Async wrapper around JobSpy's synchronous scrape_jobs().
    Iterates self._sites individually so a failure on one site does not
    abort the others.
    """

    def __init__(self, sites: list[str]):
        # source_name must be set before super().__init__() which validates it
        self.source_name = "_".join(sites)
        super().__init__()
        self._sites = sites

    async def fetch(self, role: str, limit: int) -> list[dict]:
        try:
            from jobspy import scrape_jobs
        except ImportError:
            raise RuntimeError(
                "python-jobspy not installed — run: pip install python-jobspy"
            )

        per_site_limit = max(5, limit // max(1, len(self._sites)))
        all_jobs: list[dict] = []

        # Fetch each site individually so failures are isolated.
        for site in self._sites:
            site_jobs = await self._fetch_one_site(
                scrape_jobs, site, role, per_site_limit
            )
            all_jobs.extend(site_jobs)
            if len(all_jobs) >= limit:
                break

        self._jobs_fetched = len(all_jobs)
        return all_jobs[:limit]

    async def _fetch_one_site(
        self, scrape_jobs_fn, site: str, role: str, limit: int
    ) -> list[dict]:
        """Run scrape_jobs for a single site, recording health independently."""
        canonical = _REVERSE_SITE_ALIASES.get(site, site)
        start = time.time()

        def _run() -> list[dict]:
            # Scale results_wanted to 2-3× the per-source cap, capped at 200
            # (jobspy's effective per-call upper bound — beyond that, sites
            # rate-limit pagination). The previous cap of 50 prevented deep
            # scans from ever exceeding 50 jobs from any jobspy source.
            results_wanted = min(max(limit * 2, 30), 200)
            # hours_old window scales with limit. Quick/standard scans look
            # at the freshest 72h; deep scans widen to 1 week so there's
            # actually enough supply to fulfil the larger budget.
            hours_window = 168 if limit >= 30 else 72
            df = scrape_jobs_fn(
                site_name=[site],
                search_term=role,
                results_wanted=results_wanted,
                hours_old=hours_window,
                linkedin_fetch_description=True,
                description_format="markdown",
                verbose=0,
            )
            if df is None or df.empty:
                return []
            return df.to_dict(orient="records")

        try:
            raw_records = await asyncio.to_thread(_run)
        except Exception as e:
            duration = time.time() - start
            self.logger.warning(
                "jobspy_site_failed",
                source=canonical,
                site=site,
                error=str(e),
            )
            await source_health.record_attempt(
                source=canonical,
                success=False,
                duration_seconds=duration,
                error=str(e),
            )
            return []

        jobs: list[dict] = []
        for rec in raw_records:
            title = str(rec.get("title") or "").strip()
            company = str(rec.get("company") or "").strip()
            if not title or not company:
                continue

            desc = str(rec.get("description") or "")
            if not self._matches_role(title, desc, role):
                continue

            apply_url = str(rec.get("job_url") or rec.get("job_url_direct") or "")
            location = _format_location(rec)
            posted_at = _format_date(rec.get("date_posted"))
            salary_raw = _format_salary(rec)
            external_id = str(rec.get("id") or "")
            site_label = str(rec.get("site") or canonical)

            jobs.append(self._normalise_job(
                title=title,
                company=company,
                description_html=desc,
                apply_url=apply_url,
                source=site_label,
                location=location,
                posted_at=posted_at,
                external_id=external_id or None,
                salary_raw=salary_raw,
            ))

            if len(jobs) >= limit:
                break

        duration = time.time() - start
        self.logger.info(
            "jobspy_site_complete",
            source=canonical,
            site=site,
            role=role,
            raw=len(raw_records),
            matched=len(jobs),
            duration_s=round(duration, 2),
        )
        await source_health.record_attempt(
            source=canonical,
            success=True,
            jobs_returned=len(jobs),
            duration_seconds=duration,
        )
        return jobs


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _format_location(rec: dict) -> Optional[str]:
    loc = rec.get("location") or ""
    return str(loc).strip() or None


def _format_date(value) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day,
                        tzinfo=timezone.utc).isoformat()
    return str(value) if value else None


def _format_salary(rec: dict) -> Optional[str]:
    import math
    def _safe_int(v):
        try:
            f = float(v)
            return None if math.isnan(f) or math.isinf(f) else int(f)
        except (TypeError, ValueError):
            return None

    min_amt = _safe_int(rec.get("min_amount"))
    max_amt = _safe_int(rec.get("max_amount"))
    interval = str(rec.get("interval") or "").strip()
    currency = str(rec.get("currency") or "").strip()
    if min_amt and max_amt:
        return f"{currency}{min_amt:,}–{currency}{max_amt:,} {interval}".strip()
    if max_amt:
        return f"Up to {currency}{max_amt:,} {interval}".strip()
    return None
