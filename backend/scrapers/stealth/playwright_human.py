"""
Playwright human-pacing helpers — session warm-up, reading delays,
mouse-and-scroll simulation, cookie-context reuse.

Used by Playwright-based scrapers (Workday, etc.) to make their browser
sessions look like a real person browsing rather than a tight scrape loop.

Each helper is a no-op when JIA_HUMAN_PACING=0, so this layer can be
disabled cleanly in tests.
"""
from __future__ import annotations

import asyncio
import random
from pathlib import Path
from typing import Optional

from scrapers.stealth.human_pacing import is_enabled
from services.logger import get_logger

logger = get_logger("playwright_human")

# Persistent cookie storage — reused across sessions so target sites see
# us as a "returning visitor" with history rather than a fresh-incognito
# stranger every time. One file per host so cross-host fingerprinting
# doesn't leak.
_COOKIE_DIR = Path("/tmp/jia-playwright-state")


def cookie_state_path(host: str) -> Path:
    """Return the persistent storage_state path for a host."""
    _COOKIE_DIR.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() else "_" for c in host)
    return _COOKIE_DIR / f"{safe}.json"


# ---------------------------------------------------------------------------
# Reading delay — wait realistically before extracting / clicking
# ---------------------------------------------------------------------------

async def reading_delay(min_ms: int = 1500, max_ms: int = 4000) -> None:
    """
    Sleep as if reading the loaded page. Real users spend 2-5 seconds
    orienting on a fresh page before scrolling/clicking; instant scraping
    is one of the easiest behavioral tells.
    """
    if not is_enabled():
        return
    ms = random.uniform(min_ms, max_ms)
    await asyncio.sleep(ms / 1000.0)


# ---------------------------------------------------------------------------
# Mouse + scroll simulation — defeats behavioral analytics that look for
# zero pointer movement / instant scroll-to-bottom patterns.
# ---------------------------------------------------------------------------

async def humanize_interaction(page) -> None:
    """
    Perform a sequence of small mouse moves + scrolls to look like a person
    glancing around the page. Operates on a Playwright Page instance.

    No-op if pacing is disabled or the page is closed.
    """
    if not is_enabled():
        return
    try:
        # Random mouse moves — 3 short hops with curves
        viewport = page.viewport_size or {"width": 1280, "height": 800}
        for _ in range(random.randint(2, 4)):
            x = random.randint(100, viewport["width"] - 100)
            y = random.randint(100, viewport["height"] - 100)
            steps = random.randint(8, 18)  # smooth curve
            await page.mouse.move(x, y, steps=steps)
            await asyncio.sleep(random.uniform(0.15, 0.5))

        # 2-3 small scrolls
        for _ in range(random.randint(2, 3)):
            delta = random.randint(120, 360)
            await page.mouse.wheel(0, delta)
            await asyncio.sleep(random.uniform(0.4, 1.1))
    except Exception as e:
        # Best-effort — humanization should never break a scrape
        logger.debug("humanize_failed", error=str(e))


# ---------------------------------------------------------------------------
# Session warm-up — visit homepage before drilling into target page
# ---------------------------------------------------------------------------

async def warmup_session(page, homepage_url: str) -> None:
    """
    Navigate to a homepage / landing page, then linger before the next
    request. A real user almost never lands directly on a deep job-detail
    URL as their first request — bot-detection systems weight this heavily.
    """
    if not is_enabled():
        return
    try:
        await page.goto(homepage_url, wait_until="domcontentloaded", timeout=15000)
        await reading_delay(1000, 2500)
        await humanize_interaction(page)
    except Exception as e:
        logger.debug("warmup_failed", url=homepage_url, error=str(e))


# ---------------------------------------------------------------------------
# Context loader — reuse cookies/storage from last session for a host
# ---------------------------------------------------------------------------

def storage_state_for(host: str) -> Optional[dict]:
    """
    Returns a dict suitable for `browser.new_context(storage_state=...)`,
    or None if no prior session exists. Loads from the persistent cookie
    file. Safe to ignore on first visit (returns None).
    """
    if not is_enabled():
        return None
    path = cookie_state_path(host)
    if not path.exists():
        return None
    try:
        import json
        return json.loads(path.read_text())
    except Exception as e:
        logger.debug("storage_state_load_failed", host=host, error=str(e))
        return None


async def save_storage_state(context, host: str) -> None:
    """Persist the current Playwright context's cookies+storage for next session."""
    if not is_enabled():
        return
    path = cookie_state_path(host)
    try:
        await context.storage_state(path=str(path))
    except Exception as e:
        logger.debug("storage_state_save_failed", host=host, error=str(e))
