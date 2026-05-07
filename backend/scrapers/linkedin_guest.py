"""
LinkedIn Guest API scraper — no login, no credentials, no Playwright.

Uses LinkedIn's undocumented guest search endpoint that powers the public
/jobs/search page. Returns up to 25 results per page; paginates via `start`.

Endpoint:
  GET https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search
      ?keywords=<role>&location=<location>&start=<offset>&f_TPR=r259200

Job detail (full description):
  GET https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/<job_id>

Rate limits: ~10 pages (~250 jobs) per IP before soft throttling.
"""
import asyncio
import re
from datetime import datetime, timezone, timedelta
from typing import Optional
from html.parser import HTMLParser

from scrapers.base import BaseScraper

_SEARCH_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
_DETAIL_URL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"
_ORIGIN = "https://www.linkedin.com"

# f_TPR values: r86400=24h, r259200=3d, r604800=7d
_RECENCY_FILTER = "r259200"   # 3 days
PAGE_SIZE = 25
MAX_PAGES = 6                 # 150 jobs max per call
MAX_DETAIL_CONCURRENT = 4    # fetch descriptions in small batches

_LI_HEADERS = {
    "Referer": "https://www.linkedin.com/jobs/search/",
    "X-Li-Lang": "en_US",
    "X-Requested-With": "XMLHttpRequest",
}


class LinkedInGuestScraper(BaseScraper):
    source_name = "linkedin"

    async def fetch(self, role: str, limit: int) -> list[dict]:
        self._rotate_fingerprint()

        stubs: list[dict] = []

        for page in range(MAX_PAGES):
            if len(stubs) >= limit * 2:
                break
            try:
                page_stubs = await self._fetch_page(role, page * PAGE_SIZE)
            except RuntimeError as e:
                self.logger.warning("page_failed", source=self.source_name,
                                    page=page, error=str(e))
                break
            if not page_stubs:
                break
            stubs.extend(page_stubs)
            await asyncio.sleep(1.2)   # polite gap between pages

        # Filter by role, then fetch descriptions for top candidates
        candidates = [s for s in stubs if self._matches_role(
            s["title"], s.get("snippet", ""), role
        )][:limit * 2]

        # Fetch full descriptions in small concurrent batches
        jobs: list[dict] = []
        for i in range(0, min(len(candidates), limit), MAX_DETAIL_CONCURRENT):
            batch = candidates[i:i + MAX_DETAIL_CONCURRENT]
            descriptions = await asyncio.gather(
                *[self._fetch_description(s["job_id"]) for s in batch],
                return_exceptions=True,
            )
            for stub, desc in zip(batch, descriptions):
                if isinstance(desc, Exception):
                    desc_html = stub.get("snippet", "")
                else:
                    desc_html = desc or stub.get("snippet", "")

                full_text = self._normalise_job(
                    stub["title"], stub["company"], desc_html, "", self.source_name
                )["description"]

                if not self._matches_role(stub["title"], full_text, role):
                    continue

                jobs.append(self._normalise_job(
                    title=stub["title"],
                    company=stub["company"],
                    description_html=desc_html,
                    apply_url=stub.get("apply_url", ""),
                    source=self.source_name,
                    location=stub.get("location"),
                    posted_at=stub.get("posted_at"),
                    external_id=stub["job_id"],
                ))
                if len(jobs) >= limit:
                    break

            if len(jobs) >= limit:
                break

        self._jobs_fetched = len(jobs)
        self.logger.info("fetch_complete", source=self.source_name,
                         role=role, limit=limit, stubs=len(stubs),
                         candidates=len(candidates), total=len(jobs))
        return jobs

    # ------------------------------------------------------------------
    # Search page
    # ------------------------------------------------------------------

    async def _fetch_page(self, role: str, start: int) -> list[dict]:
        params = {
            "keywords": role,
            "location": "",
            "start": str(start),
            "f_TPR": _RECENCY_FILTER,
        }
        status, body, _ = await self._get(
            _SEARCH_URL, params=params, api_call=True,
            origin=_ORIGIN, extra_headers=_LI_HEADERS,
        )
        if status != 200:
            raise RuntimeError(f"LinkedIn guest search HTTP {status}")
        return _parse_search_cards(body)

    # ------------------------------------------------------------------
    # Job detail page
    # ------------------------------------------------------------------

    async def _fetch_description(self, job_id: str) -> str:
        try:
            status, body, _ = await self._get(
                _DETAIL_URL.format(job_id=job_id),
                api_call=True, origin=_ORIGIN,
                extra_headers=_LI_HEADERS,
            )
            if status == 200:
                return _extract_description(body)
        except Exception:
            pass
        return ""


# ---------------------------------------------------------------------------
# HTML parsers — LinkedIn guest API returns HTML fragments
# ---------------------------------------------------------------------------

def _parse_search_cards(html: str) -> list[dict]:
    """Extract job stubs from the search results HTML fragment."""
    jobs = []

    # Split on <li> boundaries — each <li> is one job card
    for card_html in re.findall(r'<li>(.*?)</li>', html, re.DOTALL):
        if 'data-entity-urn' not in card_html:
            continue

        job: dict = {}

        # Job ID from data-entity-urn="urn:li:jobPosting:1234567"
        id_match = re.search(r'data-entity-urn="urn:li:jobPosting:(\d+)"', card_html)
        if not id_match:
            continue
        job["job_id"] = id_match.group(1)

        # Apply URL from base-card__full-link href
        url_match = re.search(r'href="(https://www\.linkedin\.com/jobs/view/[^"]+)"',
                               card_html)
        if url_match:
            # Strip tracking params after ?
            raw_url = url_match.group(1)
            job["apply_url"] = raw_url.split("?")[0]
        else:
            job["apply_url"] = f"https://www.linkedin.com/jobs/view/{job['job_id']}"

        # Title — in <h3 class="base-search-card__title"> or <span class="sr-only">
        t_match = re.search(r'<h3[^>]*base-search-card__title[^>]*>([\s\S]*?)</h3>',
                             card_html)
        if not t_match:
            t_match = re.search(r'<span[^>]*sr-only[^>]*>([\s\S]*?)</span>', card_html)
        job["title"] = _clean(t_match.group(1)) if t_match else ""

        # Company — in <h4 class="base-search-card__subtitle"> → <a>Company</a>
        co_match = re.search(r'<h4[^>]*base-search-card__subtitle[^>]*>([\s\S]*?)</h4>',
                              card_html)
        job["company"] = _clean(co_match.group(1)) if co_match else ""

        # Location — <span class="job-search-card__location">
        loc_match = re.search(r'<span[^>]*job-search-card__location[^>]*>([\s\S]*?)</span>',
                               card_html)
        job["location"] = _clean(loc_match.group(1)) if loc_match else None

        # Posted date — <time ... datetime="2026-05-05">
        date_match = re.search(r'<time[^>]*datetime="([^"]+)"', card_html)
        job["posted_at"] = date_match.group(1) if date_match else None

        job["snippet"] = ""

        if job["title"] and job["company"]:
            jobs.append(job)

    return jobs


def _extract_description(html: str) -> str:
    """Pull the job description section from the detail page HTML."""
    # LinkedIn wraps description in show-more-less-html or description__text
    for pattern in [
        r'<div[^>]*class="[^"]*show-more-less-html__markup[^"]*"[^>]*>(.*?)</div>',
        r'<div[^>]*class="[^"]*description__text[^"]*"[^>]*>(.*?)</div>',
        r'<section[^>]*class="[^"]*description[^"]*"[^>]*>(.*?)</section>',
    ]:
        m = re.search(pattern, html, re.DOTALL)
        if m:
            return m.group(1).strip()
    return html  # fallback: return full page for _strip_html to process


def _clean(html: str) -> str:
    """Strip tags and normalise whitespace."""
    text = re.sub(r"<[^>]+>", " ", html)
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace(
        "&gt;", ">").replace("&nbsp;", " ").replace("&#39;", "'").replace("&quot;", '"')
    return re.sub(r"\s+", " ", text).strip()
