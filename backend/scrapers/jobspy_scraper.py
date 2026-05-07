"""
JobSpy-based scraper — covers Indeed, Glassdoor, ZipRecruiter, Google Jobs,
and LinkedIn (via JobSpy's guest-API implementation).

JobSpy is synchronous (uses requests internally); we run it in a thread pool
via asyncio.to_thread so it never blocks the event loop.

Site names (passed to JobSpy's site_name param):
  "linkedin"      → LinkedIn guest API (via JobSpy)
  "indeed"        → Indeed
  "glassdoor"     → Glassdoor
  "zip_recruiter" → ZipRecruiter
  "google"        → Google Jobs

Usage in _SCRAPER_MAP:
  ("scrapers.jobspy_scraper", "JobSpyScraper", {"sites": ["indeed"]})
"""
import asyncio
import logging
from datetime import date, datetime, timezone
from typing import Optional

from scrapers.base import BaseScraper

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


class JobSpyScraper(BaseScraper):
    """
    Thin async wrapper around JobSpy's synchronous scrape_jobs().
    Instantiate with the sites list you want to scrape.
    """

    def __init__(self, sites: list[str]):
        # source_name must be set before super().__init__() which validates it
        self.source_name = "_".join(sites)   # e.g. "indeed" or "zip_recruiter"
        super().__init__()
        self._sites = sites

    async def fetch(self, role: str, limit: int) -> list[dict]:
        try:
            from jobspy import scrape_jobs
        except ImportError:
            raise RuntimeError("python-jobspy not installed — run: pip install python-jobspy")

        def _run() -> list[dict]:
            df = scrape_jobs(
                site_name=self._sites,
                search_term=role,
                results_wanted=min(limit * 2, 50),   # over-fetch for filtering
                hours_old=72,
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
            self.logger.warning(
                "jobspy_failed",
                source=self.source_name,
                sites=self._sites,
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
            site = str(rec.get("site") or self._sites[0])

            jobs.append(self._normalise_job(
                title=title,
                company=company,
                description_html=desc,
                apply_url=apply_url,
                source=site,
                location=location,
                posted_at=posted_at,
                external_id=external_id or None,
                salary_raw=salary_raw,
            ))

            if len(jobs) >= limit:
                break

        self._jobs_fetched = len(jobs)
        self.logger.info(
            "fetch_complete",
            source=self.source_name,
            sites=self._sites,
            role=role,
            raw=len(raw_records),
            matched=len(jobs),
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
