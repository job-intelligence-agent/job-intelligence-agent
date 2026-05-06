"""
Naukri scraper — Playwright-based. Relatively scrape-friendly structure.
Primary market: India. Useful for global remote roles and India-based positions.

Strategy:
  1. Search: /jobs-listings/{role}-jobs  (Naukri uses URL-encoded role in path)
  2. Job cards load via JS — wait for selector before extracting
  3. Each card has apply link directly accessible without detail page visit
  4. Full JD available in card expand or detail page
"""
import asyncio
import re
from datetime import datetime, timezone, timedelta
from typing import Optional

from scrapers.base import BaseScraper
from scrapers.stealth.block_detector import inspect as detect_block
from scrapers.stealth.request_pacer import pace_sync
from scrapers.stealth.header_forge import forge

NAUKRI_BASE = "https://www.naukri.com"
RECENCY_HOURS = 72


class NaukriScraper(BaseScraper):
    source_name = "naukri"

    async def fetch(self, role: str, limit: int) -> list[dict]:
        try:
            from playwright.async_api import async_playwright, TimeoutError as PWTimeout
        except ImportError:
            raise RuntimeError("playwright not installed")

        self._rotate_fingerprint()
        fp = self._fingerprint
        jobs: list[dict] = []

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            ctx = await browser.new_context(**fp.to_playwright_context())
            page = await ctx.new_page()
            await page.set_extra_http_headers(forge(fp))

            try:
                role_slug = _role_to_slug(role)
                url = f"{NAUKRI_BASE}/{role_slug}-jobs"

                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                    # Naukri cards load via JS — wait for article elements
                    await page.wait_for_selector("article.jobTuple", timeout=10_000)
                except PWTimeout:
                    self.logger.warning(
                        "page_timeout", source=self.source_name, url=url
                    )
                    return jobs

                body = await page.content()
                block = detect_block(200, body)
                if block.blocked:
                    self.logger.warning(
                        "block_detected",
                        source=self.source_name,
                        reason=block.reason,
                    )
                    return jobs

                cards = await self._extract_cards(page)

                for card in cards:
                    if len(jobs) >= limit:
                        break

                    if _is_stale(card.get("posted_raw", "")):
                        continue

                    if self._matches_role(
                        card.get("title", ""), card.get("description", ""), role
                    ):
                        jobs.append(self._normalise_job(
                            title=card.get("title", ""),
                            company=card.get("company", ""),
                            description_html=card.get("description", ""),
                            apply_url=card.get("apply_url", ""),
                            source=self.source_name,
                            location=card.get("location"),
                            posted_at=card.get("posted_at"),
                            external_id=card.get("job_id"),
                            salary_raw=card.get("salary_raw"),
                        ))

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

    async def _extract_cards(self, page) -> list[dict]:
        cards = []
        try:
            elements = await page.query_selector_all("article.jobTuple")
            for el in elements:
                try:
                    title_el = await el.query_selector("a.title")
                    company_el = await el.query_selector("a.subTitle")
                    location_el = await el.query_selector(".locWdth")
                    exp_el = await el.query_selector(".expwdth")
                    salary_el = await el.query_selector(".salary")
                    date_el = await el.query_selector(".type span")
                    desc_el = await el.query_selector(".job-description")

                    title = await title_el.inner_text() if title_el else ""
                    apply_url = await title_el.get_attribute("href") if title_el else ""
                    company = await company_el.inner_text() if company_el else ""
                    location = await location_el.inner_text() if location_el else None
                    salary_raw = await salary_el.inner_text() if salary_el else None
                    posted_raw = await date_el.inner_text() if date_el else ""
                    description = await desc_el.inner_html() if desc_el else ""

                    job_id = _extract_job_id(apply_url)

                    if title and company:
                        cards.append({
                            "job_id": job_id,
                            "title": title.strip(),
                            "company": company.strip(),
                            "location": location.strip() if location else None,
                            "posted_raw": posted_raw.strip(),
                            "posted_at": _parse_naukri_date(posted_raw),
                            "apply_url": apply_url or "",
                            "description": description,
                            "salary_raw": salary_raw,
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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _role_to_slug(role: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", role.lower().strip()).strip("-")


def _extract_job_id(url: str) -> Optional[str]:
    match = re.search(r"-(\d+)\.htm", url or "")
    return match.group(1) if match else None


def _parse_naukri_date(raw: str) -> Optional[str]:
    raw = raw.lower().strip()
    now = datetime.now(timezone.utc)
    if not raw or "just now" in raw or "today" in raw:
        return now.isoformat()
    match = re.search(r"(\d+)\s*(day|hour)", raw)
    if match:
        n, unit = int(match.group(1)), match.group(2)
        delta = timedelta(days=n) if "day" in unit else timedelta(hours=n)
        return (now - delta).isoformat()
    return None


def _is_stale(posted_raw: str) -> bool:
    raw = posted_raw.lower()
    match = re.search(r"(\d+)\s*day", raw)
    if match and int(match.group(1)) > (RECENCY_HOURS // 24):
        return True
    return "30+" in raw or "month" in raw
