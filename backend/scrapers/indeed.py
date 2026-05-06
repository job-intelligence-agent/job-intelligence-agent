"""
Indeed scraper — Playwright-based (JS-heavy site, requires browser rendering).
Grey-area ToS — documented in ETHICS.md. Personal use only, rate-limited.

Strategy:
  1. Search page: /jobs?q={role}&sort=date  (sorted by date = freshest first)
  2. Extract job cards from search results
  3. For each card: navigate to job detail page for full description
  4. Recency filter: skip jobs older than 72h where date is parseable
"""
import asyncio
import re
from datetime import datetime, timezone, timedelta
from typing import Optional

from scrapers.base import BaseScraper
from scrapers.stealth.block_detector import inspect as detect_block, backoff_seconds
from scrapers.stealth.fingerprint_rotator import next_fingerprint
from scrapers.stealth.header_forge import forge
from scrapers.stealth.request_pacer import pace_sync
from services.logger import get_logger

INDEED_BASE = "https://www.indeed.com"
RECENCY_HOURS = 72
MAX_PAGES = 5          # max search result pages to walk
JOBS_PER_PAGE = 15     # indeed shows ~15 cards per page


class IndeedScraper(BaseScraper):
    source_name = "indeed"

    async def fetch(self, role: str, limit: int) -> list[dict]:
        """
        Scrape Indeed job listings for the given role up to limit.
        Uses Playwright with full stealth fingerprint.
        """
        try:
            from playwright.async_api import async_playwright, TimeoutError as PWTimeout
        except ImportError:
            raise RuntimeError("playwright not installed — run: pip install playwright")

        self._rotate_fingerprint()
        fp = self._fingerprint
        jobs: list[dict] = []

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            ctx = await browser.new_context(**fp.to_playwright_context())
            page = await ctx.new_page()

            # Set extra headers consistent with fingerprint
            await page.set_extra_http_headers(forge(fp))

            try:
                page_num = 0
                while len(jobs) < limit and page_num < MAX_PAGES:
                    start = page_num * JOBS_PER_PAGE
                    url = (
                        f"{INDEED_BASE}/jobs"
                        f"?q={_url_encode(role)}&sort=date&start={start}"
                    )

                    try:
                        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                    except PWTimeout:
                        self.logger.warning(
                            "page_timeout",
                            source=self.source_name,
                            url=url,
                            page_num=page_num,
                        )
                        break

                    # Block detection on page content
                    body = await page.content()
                    block = detect_block(200, body)
                    if block.blocked:
                        self.logger.warning(
                            "block_detected",
                            source=self.source_name,
                            reason=block.reason,
                            page_num=page_num,
                        )
                        break

                    cards = await self._extract_cards(page)
                    if not cards:
                        break  # no more results

                    for card in cards:
                        if len(jobs) >= limit:
                            break

                        # Skip stale jobs where we can parse the date
                        if _is_stale(card.get("posted_raw", "")):
                            continue

                        # Fetch full JD if we have a detail URL
                        if card.get("detail_url"):
                            card = await self._fetch_detail(page, card)

                        if self._matches_role(
                            card.get("title", ""),
                            card.get("description", ""),
                            role,
                        ):
                            jobs.append(self._normalise_job(
                                title=card.get("title", ""),
                                company=card.get("company", ""),
                                description_html=card.get("description", ""),
                                apply_url=card.get("detail_url", ""),
                                source=self.source_name,
                                location=card.get("location"),
                                posted_at=card.get("posted_at"),
                                external_id=card.get("job_id"),
                                salary_raw=card.get("salary_raw"),
                            ))

                    page_num += 1
                    await asyncio.sleep(pace_sync(2000).delay_seconds)

            finally:
                await browser.close()

        self._jobs_fetched = len(jobs)
        self.logger.info(
            "fetch_complete",
            source=self.source_name,
            role=role,
            limit=limit,
            total=len(jobs),
        )
        return jobs

    # ------------------------------------------------------------------
    # DOM extraction helpers
    # ------------------------------------------------------------------

    async def _extract_cards(self, page) -> list[dict]:
        """Extract job cards from an Indeed search results page."""
        cards = []
        try:
            # Indeed job cards are in <div data-jk="..."> elements
            elements = await page.query_selector_all('[data-jk]')
            for el in elements:
                try:
                    job_id = await el.get_attribute("data-jk")
                    title_el = await el.query_selector('[class*="jobTitle"]')
                    company_el = await el.query_selector('[data-testid="company-name"]')
                    location_el = await el.query_selector('[data-testid="text-location"]')
                    date_el = await el.query_selector('[data-testid="myJobsStateDate"]')
                    salary_el = await el.query_selector('[class*="salary"]')

                    title = await title_el.inner_text() if title_el else ""
                    company = await company_el.inner_text() if company_el else ""
                    location = await location_el.inner_text() if location_el else None
                    posted_raw = await date_el.inner_text() if date_el else ""
                    salary_raw = await salary_el.inner_text() if salary_el else None

                    detail_url = f"{INDEED_BASE}/viewjob?jk={job_id}" if job_id else ""

                    if title and company:
                        cards.append({
                            "job_id": job_id,
                            "title": title.strip(),
                            "company": company.strip(),
                            "location": location.strip() if location else None,
                            "posted_raw": posted_raw.strip(),
                            "posted_at": _parse_relative_date(posted_raw),
                            "detail_url": detail_url,
                            "salary_raw": salary_raw,
                            "description": "",
                        })
                except Exception:
                    continue
        except Exception as e:
            self.logger.warning(
                "card_extraction_failed",
                source=self.source_name,
                error=str(e),
            )
        return cards

    async def _fetch_detail(self, page, card: dict) -> dict:
        """Navigate to job detail page and extract full description."""
        url = card["detail_url"]
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=20_000)
            desc_el = await page.query_selector('[id="jobDescriptionText"]')
            if desc_el:
                card["description"] = await desc_el.inner_html()
        except Exception as e:
            self.logger.warning(
                "detail_fetch_failed",
                source=self.source_name,
                url=url,
                error=str(e),
            )
        return card


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _url_encode(text: str) -> str:
    import urllib.parse
    return urllib.parse.quote_plus(text)


def _parse_relative_date(raw: str) -> Optional[str]:
    """
    Convert Indeed relative dates ('Posted 2 days ago', 'Just posted') to ISO.
    Returns None if unparseable.
    """
    raw = raw.lower().strip()
    now = datetime.now(timezone.utc)

    if not raw or "just posted" in raw or "today" in raw:
        return now.isoformat()

    match = re.search(r"(\d+)\s*(day|hour|minute)", raw)
    if match:
        n = int(match.group(1))
        unit = match.group(2)
        if "day" in unit:
            return (now - timedelta(days=n)).isoformat()
        elif "hour" in unit:
            return (now - timedelta(hours=n)).isoformat()
        elif "minute" in unit:
            return (now - timedelta(minutes=n)).isoformat()

    return None


def _is_stale(posted_raw: str) -> bool:
    """True if the posting is clearly older than RECENCY_HOURS."""
    raw = posted_raw.lower()
    match = re.search(r"(\d+)\s*day", raw)
    if match:
        days = int(match.group(1))
        return days > (RECENCY_HOURS // 24)
    if "30+" in raw or "month" in raw:
        return True
    return False
