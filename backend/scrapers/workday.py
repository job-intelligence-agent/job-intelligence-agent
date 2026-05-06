"""
Workday scraper — Playwright-based. Workday ATS used by many enterprise companies.

Workday URLs follow the pattern:
  https://{company}.wd{n}.myworkdayjobs.com/en-US/{career_site}/jobs

Strategy:
  1. Navigate to each configured company's Workday career page
  2. Enter role in search box, submit
  3. Extract job cards (Workday renders via React — wait for load)
  4. For each card: extract title, location, posted date, apply link
  5. Follow apply link for full JD when needed
"""
import asyncio
import re
from datetime import datetime, timezone, timedelta
from typing import Optional

from scrapers.base import BaseScraper
from scrapers.stealth.block_detector import inspect as detect_block
from scrapers.stealth.request_pacer import pace_sync
from scrapers.stealth.header_forge import forge

RECENCY_HOURS = 72

# ---------------------------------------------------------------------------
# Company → Workday career site config
# Format: {company: (subdomain, wd_version, career_site_name)}
# ---------------------------------------------------------------------------

COMPANY_CONFIGS: dict[str, tuple[str, str, str]] = {
    "Microsoft": ("microsoft", "5", "External"),
    "Google": ("google", "1", "External"),
    "Amazon": ("amazon", "2", "External"),
    "Meta": ("meta", "5", "External"),
    "Goldman Sachs": ("goldmansachs", "1", "External"),
    "JPMorgan": ("jpmorgan", "1", "jpmc"),
    "Lockheed Martin": ("lmco", "1", "External"),
    "Raytheon": ("rtx", "5", "External"),
    "Booz Allen Hamilton": ("bah", "5", "External"),
    "Leidos": ("leidos", "1", "External"),
    "SAIC": ("saic", "1", "External"),
    "ManTech": ("mantech", "5", "External"),
}


class WorkdayScraper(BaseScraper):
    source_name = "workday"

    def __init__(self, company_configs: Optional[dict] = None):
        super().__init__()
        self._configs = company_configs or COMPANY_CONFIGS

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

            for company, (subdomain, wd_ver, site) in self._configs.items():
                if len(jobs) >= limit:
                    break

                ctx = await browser.new_context(**fp.to_playwright_context())
                page = await ctx.new_page()
                await page.set_extra_http_headers(forge(fp))

                try:
                    company_jobs = await self._scrape_company(
                        page, company, subdomain, wd_ver, site, role,
                        limit - len(jobs),
                    )
                    jobs.extend(company_jobs)
                except RuntimeError as e:
                    self.logger.warning(
                        "company_skipped",
                        source=self.source_name,
                        company=company,
                        reason=str(e),
                    )
                except Exception as e:
                    self.logger.warning(
                        "company_error",
                        source=self.source_name,
                        company=company,
                        error=str(e),
                    )
                finally:
                    await ctx.close()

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

    async def _scrape_company(
        self,
        page,
        company: str,
        subdomain: str,
        wd_ver: str,
        site: str,
        role: str,
        limit: int,
    ) -> list[dict]:
        from playwright.async_api import TimeoutError as PWTimeout

        base_url = f"https://{subdomain}.wd{wd_ver}.myworkdayjobs.com/en-US/{site}"
        search_url = f"{base_url}?q={_url_encode(role)}"

        try:
            await page.goto(search_url, wait_until="domcontentloaded", timeout=30_000)
            # Workday loads results via React — wait for list items
            await page.wait_for_selector(
                'li[class*="css-"] a[data-automation-id="jobTitle"]',
                timeout=12_000,
            )
        except PWTimeout:
            raise RuntimeError(f"Workday page timeout for {company}")

        body = await page.content()
        block = detect_block(200, body)
        if block.blocked:
            raise RuntimeError(f"Blocked on {company} Workday: {block.reason}")

        jobs = []
        cards = await page.query_selector_all(
            'li[class*="css-"] a[data-automation-id="jobTitle"]'
        )

        for card in cards[:limit]:
            if len(jobs) >= limit:
                break
            try:
                title = await card.inner_text()
                href = await card.get_attribute("href")
                apply_url = f"https://{subdomain}.wd{wd_ver}.myworkdayjobs.com{href}" if href else ""

                # Location and date siblings
                parent = await card.evaluate_handle("el => el.closest('li')")
                location_el = await parent.query_selector('[data-automation-id="location"]')
                date_el = await parent.query_selector('[data-automation-id="postedOn"]')

                location = await location_el.inner_text() if location_el else None
                posted_raw = await date_el.inner_text() if date_el else ""
                posted_at = _parse_workday_date(posted_raw)

                if _is_stale(posted_raw):
                    continue

                # Quick description from card if available
                desc_el = await parent.query_selector('[data-automation-id="jobPostingDescription"]')
                description = await desc_el.inner_html() if desc_el else ""

                if self._matches_role(title, description, role):
                    jobs.append(self._normalise_job(
                        title=title.strip(),
                        company=company,
                        description_html=description,
                        apply_url=apply_url,
                        source=self.source_name,
                        location=location.strip() if location else None,
                        posted_at=posted_at,
                        external_id=_extract_workday_id(href or ""),
                    ))
            except Exception:
                continue

        self.logger.info(
            "company_scraped",
            source=self.source_name,
            company=company,
            matched=len(jobs),
        )
        return jobs


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _url_encode(text: str) -> str:
    import urllib.parse
    return urllib.parse.quote_plus(text)


def _parse_workday_date(raw: str) -> Optional[str]:
    """
    Workday shows dates like 'Posted 3 Days Ago' or 'Posted Today'.
    """
    raw = raw.lower().strip()
    now = datetime.now(timezone.utc)
    if not raw or "today" in raw:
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


def _extract_workday_id(href: str) -> Optional[str]:
    match = re.search(r"/job/([A-Za-z0-9_-]+)", href)
    return match.group(1) if match else None
