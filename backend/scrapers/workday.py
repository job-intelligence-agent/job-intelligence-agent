"""
Workday scraper — Playwright-based. Workday ATS used by many enterprise companies.

Workday URLs follow the pattern:
  https://{tenant}.wd{n}.myworkdayjobs.com/en-US/{career_site}?q={role}

Known environment requirements:
  - Requires a residential or corporate IP — Workday uses Cloudflare Bot Management
    which blocks datacenter IPs (including WSL2's virtual network range).
    In WSL2, the scraper will fail with maintenance-page redirects.
  - Playwright must be installed: pip install playwright && playwright install chromium

Fixes applied:
  1. WSL2/container Playwright flags: --no-sandbox, --disable-dev-shm-usage, --disable-gpu
  2. playwright-stealth: hides navigator.webdriver and other automation markers
  3. Early maintenance-page detection: fails fast instead of 30s timeout per company
  4. Correct tenant names for Amazon, Meta, Goldman Sachs, JPMorgan, Leidos
"""
import asyncio
import re
from datetime import datetime, timezone, timedelta
from typing import Optional

from scrapers.base import BaseScraper
from scrapers.env_detect import detect as detect_env
from scrapers.stealth.block_detector import inspect as detect_block
from scrapers.stealth.header_forge import forge
from scrapers.stealth.playwright_human import (
    humanize_interaction, reading_delay, save_storage_state,
    storage_state_for, warmup_session,
)

RECENCY_HOURS = 72

_ENV = detect_env()

# ---------------------------------------------------------------------------
# Company → Workday career site config
# Format: {company: (subdomain, wd_version, career_site_name)}
# Verified DNS-resolving tenant names (HTTP 500 = JS-redirect page = DNS OK).
# ---------------------------------------------------------------------------

COMPANY_CONFIGS: dict[str, tuple[str, str, str]] = {
    "Microsoft":          ("microsoft",       "5", "External"),
    "Google":             ("google",          "1", "External"),
    "Amazon":             ("amazon",          "1", "amazon-DC"),     # wd2 doesn't resolve
    "Meta":               ("metacareers",     "5", "External"),      # meta.wd5 → DNS fail
    "Goldman Sachs":      ("gs",              "1", "External"),      # goldmansachs.wd1 → DNS fail
    "JPMorgan":           ("jpmorganchase",   "1", "jpmc"),          # jpmorgan.wd1 → DNS fail
    "Lockheed Martin":    ("lmco",            "1", "External"),
    "Raytheon":           ("rtx",             "5", "External"),
    "Booz Allen Hamilton":("bah",             "5", "External"),
    "Leidos":             ("leidoscareers",   "1", "External"),      # leidos.wd1 → DNS fail
    "SAIC":               ("saic",            "1", "External"),
    "ManTech":            ("mantech",         "5", "External"),
}

# Browser args derived from runtime environment (WSL2/Docker/macOS/etc.)
_PW_ARGS = list(_ENV.playwright_args)

# Selectors tried in order — Workday's generated CSS class names change across
# tenant versions; data-automation-id attributes are stable.
_JOB_SELECTORS = [
    'a[data-automation-id="jobTitle"]',
    '[data-automation-id="compositeJobResultItem"] a',
    'li a[href*="/job/"]',
]


class WorkdayScraper(BaseScraper):
    source_name = "workday"

    def __init__(self, company_configs: Optional[dict] = None):
        super().__init__()
        self._configs = company_configs or COMPANY_CONFIGS

    async def fetch(self, role: str, limit: int) -> list[dict]:
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise RuntimeError("playwright not installed")

        self._rotate_fingerprint()
        fp = self._fingerprint
        jobs: list[dict] = []

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                args=_PW_ARGS,
            )

            for company, (subdomain, wd_ver, site) in self._configs.items():
                if len(jobs) >= limit:
                    break

                # Reuse cookies/storage from prior sessions to look like a
                # returning visitor with history. New context per company so
                # cross-host fingerprinting can't link us across them.
                host = f"{subdomain}.wd{wd_ver}.myworkdayjobs.com"
                ctx_kwargs = fp.to_playwright_context()
                prior_state = storage_state_for(host)
                if prior_state is not None:
                    ctx_kwargs["storage_state"] = prior_state
                ctx = await browser.new_context(**ctx_kwargs)
                page = await ctx.new_page()
                await page.set_extra_http_headers(forge(fp))

                # Apply stealth patches to hide automation markers from Workday/Cloudflare
                try:
                    from playwright_stealth import Stealth
                    await Stealth().apply_stealth_async(page)
                except ImportError:
                    pass

                # Warm-up: visit the careers landing before drilling into
                # job-search results. Real users browse to the site first;
                # bot detection weights "first request is a deep URL" heavily.
                careers_url = (
                    f"https://{subdomain}.wd{wd_ver}.myworkdayjobs.com/en-US/{site}"
                )
                await warmup_session(page, careers_url)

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
                    # Persist cookies for next visit, then close context.
                    await save_storage_state(ctx, host)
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

        search_url = (
            f"https://{subdomain}.wd{wd_ver}.myworkdayjobs.com"
            f"/en-US/{site}?q={_url_encode(role)}"
        )

        try:
            await page.goto(search_url, wait_until="domcontentloaded", timeout=30_000)
        except PWTimeout:
            raise RuntimeError(f"Workday page timeout for {company}")

        # Look at the page like a person would before extracting.
        await reading_delay(1500, 3500)
        await humanize_interaction(page)

        # Detect Cloudflare/bot-detection redirect to community.workday.com — this
        # happens immediately when the IP is blocked (datacenter, WSL2). Fail fast
        # rather than spending 15s waiting for selectors that will never appear.
        if "community.workday.com" in page.url:
            raise RuntimeError(
                f"Workday blocked for {company} — maintenance redirect "
                f"(datacenter/WSL2 IP likely blocked by Cloudflare)"
            )

        # Try selectors in order — stop at first match
        selector_hit: Optional[str] = None
        for sel in _JOB_SELECTORS:
            try:
                await page.wait_for_selector(sel, timeout=15_000)
                selector_hit = sel
                break
            except PWTimeout:
                continue

        if not selector_hit:
            raise RuntimeError(f"Workday job list never loaded for {company}")

        body = await page.content()
        block = detect_block(200, body, api_call=False)
        if block.blocked:
            raise RuntimeError(f"Blocked on {company} Workday: {block.reason}")

        cards = await page.query_selector_all(selector_hit)
        jobs = []

        for card in cards[:limit]:
            if len(jobs) >= limit:
                break
            try:
                title = (await card.inner_text()).strip()
                href = await card.get_attribute("href") or ""
                apply_url = (
                    f"https://{subdomain}.wd{wd_ver}.myworkdayjobs.com{href}"
                    if href else ""
                )

                # Location and date siblings via data-automation-id
                parent = await card.evaluate_handle("el => el.closest('li') || el.parentElement")
                location_el = await parent.query_selector('[data-automation-id="location"]')
                date_el = await parent.query_selector('[data-automation-id="postedOn"]')

                location = (await location_el.inner_text()).strip() if location_el else None
                posted_raw = (await date_el.inner_text()).strip() if date_el else ""

                if _is_stale(posted_raw):
                    continue

                posted_at = _parse_workday_date(posted_raw)
                desc_el = await parent.query_selector('[data-automation-id="jobPostingDescription"]')
                description = await desc_el.inner_html() if desc_el else ""

                if self._matches_role(title, description, role):
                    jobs.append(self._normalise_job(
                        title=title,
                        company=company,
                        description_html=description,
                        apply_url=apply_url,
                        source=self.source_name,
                        location=location,
                        posted_at=posted_at,
                        external_id=_extract_workday_id(href),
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
    """Workday shows dates like 'Posted 3 Days Ago' or 'Posted Today'."""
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
