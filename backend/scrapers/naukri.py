"""
Naukri scraper — uses Naukri's internal v2 JSON API (no Playwright, no CAPTCHA).

v3 requires reCAPTCHA; v2 works freely with the correct appid/systemid headers.
Returns up to 20 jobs per page; we paginate up to MAX_PAGES.

Field mapping (v2 keys → normalised job dict):
  post          → title
  companyName   → company
  jobDesc       → description_html
  urlStr        → apply_url
  cityfield     → location (first city token)
  jobId         → external_id
  addDate       → posted_at
  SALARY_VAR    → salary_raw
"""
import json
import re
from datetime import datetime, timezone, timedelta
from typing import Optional

from scrapers.base import BaseScraper

NAUKRI_API_V2 = "https://www.naukri.com/jobapi/v2/search"
NAUKRI_ORIGIN = "https://www.naukri.com"
RECENCY_HOURS = 72
PAGE_SIZE = 20
MAX_PAGES = 5

_NAUKRI_HEADERS = {
    "appid": "109",
    "systemid": "Naukri",
    "Referer": f"{NAUKRI_ORIGIN}/",
    "Accept": "application/json",
}


class NaukriScraper(BaseScraper):
    source_name = "naukri"

    async def fetch(self, role: str, limit: int) -> list[dict]:
        self._rotate_fingerprint()

        fresh: list[dict] = []
        backfill: list[dict] = []
        cutoff = datetime.now(timezone.utc) - timedelta(hours=RECENCY_HOURS)

        for page in range(1, MAX_PAGES + 1):
            if len(fresh) + len(backfill) >= limit * 2:
                break

            try:
                raw_jobs = await self._fetch_page(role, page)
            except RuntimeError as e:
                self.logger.warning(
                    "page_failed",
                    source=self.source_name,
                    page=page,
                    error=str(e),
                )
                break

            if not raw_jobs:
                break

            for raw in raw_jobs:
                job = self._parse_job(raw)
                if not job:
                    continue
                if not self._matches_role(job["title"], job["description"], role):
                    continue

                posted = _parse_add_date(raw.get("addDate") or raw.get("dateAdded"))
                if posted and posted >= cutoff:
                    fresh.append(job)
                else:
                    backfill.append(job)

        results = fresh[:limit]
        if len(results) < limit:
            results += backfill[:limit - len(results)]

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
    # Internal page fetch
    # ------------------------------------------------------------------

    async def _fetch_page(self, keyword: str, page: int) -> list[dict]:
        params = {
            "noOfResults": str(PAGE_SIZE),
            "keyword": keyword,
            "pageNo": str(page),
            "searchType": "adv",
            "src": "jobsearchDesk",
        }

        status, body, _ = await self._get(
            NAUKRI_API_V2,
            params=params,
            api_call=True,
            origin=NAUKRI_ORIGIN,
            extra_headers=_NAUKRI_HEADERS,
        )

        if status != 200:
            raise RuntimeError(f"Naukri v2 returned HTTP {status} on page {page}")

        try:
            data = json.loads(body)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Naukri v2 JSON parse error page {page}: {e}")

        return data.get("list") or []

    # ------------------------------------------------------------------
    # Job normalisation
    # ------------------------------------------------------------------

    def _parse_job(self, raw: dict) -> Optional[dict]:
        title = (raw.get("post") or "").strip()
        company = (raw.get("companyName") or "").strip()
        if not title or not company:
            return None

        desc_html = raw.get("jobDesc") or raw.get("tupleDesc") or ""
        apply_url = raw.get("urlStr") or ""
        if apply_url and not apply_url.startswith("http"):
            apply_url = NAUKRI_ORIGIN + apply_url

        location = _extract_location(raw.get("cityfield") or raw.get("city") or "")
        salary_raw = _extract_salary(raw)
        external_id = str(raw.get("jobId") or "").strip() or None
        posted_at = _parse_add_date(raw.get("addDate") or raw.get("dateAdded"))

        return self._normalise_job(
            title=title,
            company=company,
            description_html=desc_html,
            apply_url=apply_url,
            source=self.source_name,
            location=location,
            posted_at=posted_at.isoformat() if posted_at else None,
            external_id=external_id,
            salary_raw=salary_raw,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_LOCATION_NOISE = re.compile(
    r'(metropolitan|anywhere in|popular|preferred|top|south|north|east|west|india|'
    r'all areas|\bindia\b|jobseeker)',
    re.IGNORECASE,
)

def _extract_location(cityfield: str) -> Optional[str]:
    """Pull first 1-2 real city names from Naukri's verbose cityfield string."""
    if not cityfield:
        return None
    # Split on common separators, keep tokens that look like city names
    parts = re.split(r'[,|/]|\s{2,}', cityfield.strip())
    cities = []
    for p in parts:
        p = p.strip(" -\t")
        if not p or len(p) < 3:
            continue
        if _LOCATION_NOISE.search(p):
            continue
        # Remove state prefix like "karnataka - bengaluru" → "Bengaluru"
        if " - " in p:
            p = p.split(" - ")[-1].strip()
        if p:
            cities.append(p.title())
        if len(cities) == 2:
            break
    return ", ".join(cities) or None


def _extract_salary(raw: dict) -> Optional[str]:
    """Build a readable salary string from Naukri's split min/max fields."""
    sal_var = raw.get("SALARY_VAR") or ""
    if sal_var and sal_var not in ("0", "0-0"):
        return sal_var
    min_sal = raw.get("minSal") or 0
    max_sal = raw.get("maxSal") or 0
    if max_sal and int(max_sal) > 0:
        return f"{min_sal}-{max_sal} LPA"
    return None


def _parse_add_date(value) -> Optional[datetime]:
    """
    Naukri addDate format: '2026-05-07 03:45:07.0'
    Also handles epoch ms (int) and ISO strings.
    """
    if not value:
        return None
    # Epoch ms integer (dateAdded field is sometimes 0)
    try:
        ts = int(value)
        if ts > 0:
            return datetime.fromtimestamp(ts / 1000, tz=timezone.utc)
    except (ValueError, TypeError):
        pass
    # Naukri SQL-style datetime string
    try:
        clean = str(value).split(".")[0]  # strip fractional seconds
        dt = datetime.strptime(clean, "%Y-%m-%d %H:%M:%S")
        return dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        pass
    # ISO fallback
    try:
        dt = datetime.fromisoformat(str(value))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, TypeError):
        return None
