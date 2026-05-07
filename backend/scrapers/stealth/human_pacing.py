"""
Human-pacing layer — makes scraper requests look less like a tight loop and
more like an organic user session. Composed of four primitives that cooperate:

  1. `jitter()` — random gaussian-ish sleep between scraper calls
  2. `domain_budget()` — per-host token bucket; hosts have politeness budgets
  3. `robots()` — robots.txt awareness with disallow + crawl-delay honoring
  4. `parse_retry_after()` — extracts Retry-After header from 429 responses

Used by scrapers via composition: each `_get()` call passes through this layer
before hitting the network. Designed to be cheap and side-effect-free when
disabled (`JIA_HUMAN_PACING=0`).
"""
from __future__ import annotations

import asyncio
import os
import random
import time
import urllib.parse
from typing import Optional

import httpx

from services.logger import get_logger

logger = get_logger("human_pacing")


# ---------------------------------------------------------------------------
# Master enable/disable
# ---------------------------------------------------------------------------

def is_enabled() -> bool:
    """Master switch. Default ON; set JIA_HUMAN_PACING=0 to disable for tests."""
    return os.getenv("JIA_HUMAN_PACING", "1").lower() in ("1", "true", "yes")


# ---------------------------------------------------------------------------
# 1. Request jitter — break up regular request patterns
# ---------------------------------------------------------------------------

async def jitter(min_ms: int = 200, max_ms: int = 1500) -> None:
    """
    Sleep for a random duration. Gaussian-weighted toward the middle of the
    range so most calls feel "average human" and a minority are slow/fast —
    same shape as real reading-then-clicking behaviour.
    """
    if not is_enabled():
        return
    mid = (min_ms + max_ms) / 2
    spread = (max_ms - min_ms) / 4
    ms = max(min_ms, min(max_ms, random.gauss(mid, spread)))
    await asyncio.sleep(ms / 1000.0)


# ---------------------------------------------------------------------------
# 2. Per-domain politeness budget — limit requests per host per minute
# ---------------------------------------------------------------------------

# Per-host: list of timestamps of recent calls. Token-bucket style.
_DOMAIN_HISTORY: dict[str, list[float]] = {}
# Per-host: lock so concurrent callers wait their turn instead of all firing.
_DOMAIN_LOCKS: dict[str, asyncio.Lock] = {}

# Default budget — 20 req/min/host. Most APIs comfortably allow this; bot
# detection rarely triggers below it. Some hosts override (see below).
_DEFAULT_BUDGET_RPM = 20

# Per-host overrides for known limits.
_HOST_BUDGET_RPM: dict[str, int] = {
    "api.github.com":          10,   # unauth = 10/min for search
    "pypistats.org":           60,   # generous but be polite
    "api.npmjs.org":           60,
    "boards-api.greenhouse.io": 30,
    "api.lever.co":            30,
    "export.arxiv.org":        20,
    "hn.algolia.com":          60,
    "api.stackexchange.com":   60,
    "www.reddit.com":          15,   # tightened for politeness
    "medium.com":              20,
    "www.hacker9.com":         20,
}


def _budget_for(host: str) -> int:
    return _HOST_BUDGET_RPM.get(host.lower(), _DEFAULT_BUDGET_RPM)


def _lock_for(host: str) -> asyncio.Lock:
    if host not in _DOMAIN_LOCKS:
        _DOMAIN_LOCKS[host] = asyncio.Lock()
    return _DOMAIN_LOCKS[host]


async def domain_budget(url: str) -> None:
    """
    Block until making a request to `url`'s host is within budget. Drops
    timestamps older than 60s, then if N>=budget, sleeps until the oldest
    timestamp drops out of the window.
    """
    if not is_enabled():
        return
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    if not host:
        return
    budget = _budget_for(host)
    async with _lock_for(host):
        now = time.time()
        history = _DOMAIN_HISTORY.setdefault(host, [])
        # Drop entries older than 60s
        cutoff = now - 60
        history[:] = [t for t in history if t > cutoff]
        if len(history) >= budget:
            # Wait until the oldest entry exits the 60s window
            wait = (history[0] + 60) - now + 0.05
            if wait > 0:
                logger.debug(
                    "domain_budget_wait", host=host, wait_s=round(wait, 2),
                    used=len(history), budget=budget,
                )
                await asyncio.sleep(wait)
            now = time.time()
            cutoff = now - 60
            history[:] = [t for t in history if t > cutoff]
        history.append(now)


# ---------------------------------------------------------------------------
# 3. robots.txt awareness — fetch & honor disallow + crawl-delay
# ---------------------------------------------------------------------------

# Per-host: cached parsed robots.txt rules.
_ROBOTS_CACHE: dict[str, dict] = {}
_ROBOTS_TTL_SECONDS = 24 * 3600

_USER_AGENT = "JIA/1.0 (+job-intelligence-agent)"


async def _fetch_robots(host: str) -> dict:
    """Fetch and parse robots.txt for `host`. Returns dict with disallow + crawl_delay."""
    rules: dict = {"disallow": [], "crawl_delay": 0.0, "fetched_at": time.time()}
    url = f"https://{host}/robots.txt"
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(5.0), follow_redirects=True
        ) as client:
            r = await client.get(url, headers={"User-Agent": _USER_AGENT})
            if r.status_code != 200:
                return rules
            body = r.text
    except Exception:
        return rules

    # Lightweight parser — full RFC 9309 is overkill. We honor the global
    # User-agent: * directives (which is what bot-honoring scrapers do).
    in_block = False
    for raw_line in body.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        if ":" not in line:
            continue
        key, value = [p.strip() for p in line.split(":", 1)]
        key_low = key.lower()
        if key_low == "user-agent":
            in_block = (value == "*")
        elif in_block and key_low == "disallow" and value:
            rules["disallow"].append(value)
        elif in_block and key_low == "crawl-delay":
            try:
                rules["crawl_delay"] = float(value)
            except (ValueError, TypeError):
                pass
    return rules


async def robots_check(url: str) -> tuple[bool, float]:
    """
    Check robots.txt for the URL.
    Returns (allowed, crawl_delay_seconds).
      - `allowed=False` if a Disallow rule matches the URL path
      - `crawl_delay` is the host's crawl-delay directive in seconds (0 if not set)
    Failures (no robots.txt, network error) default to (allowed=True, delay=0).
    """
    if not is_enabled():
        return True, 0.0
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    if not host:
        return True, 0.0
    rules = _ROBOTS_CACHE.get(host)
    if rules is None or (time.time() - rules["fetched_at"]) > _ROBOTS_TTL_SECONDS:
        rules = await _fetch_robots(host)
        _ROBOTS_CACHE[host] = rules
    path = parsed.path or "/"
    for disallow in rules["disallow"]:
        if path.startswith(disallow):
            return False, rules.get("crawl_delay", 0.0)
    return True, rules.get("crawl_delay", 0.0)


# ---------------------------------------------------------------------------
# 4. Retry-After honoring on 429 responses
# ---------------------------------------------------------------------------

def parse_retry_after(value: Optional[str]) -> Optional[float]:
    """
    Parse a Retry-After header into seconds. Spec-compliant: accepts both
    delta-seconds (integer) and HTTP-date (RFC 7231 §7.1.3) forms.
    Returns None when value is missing or unparseable.
    """
    if not value:
        return None
    value = value.strip()
    # Delta-seconds form
    try:
        return float(value)
    except (ValueError, TypeError):
        pass
    # HTTP-date form
    try:
        from email.utils import parsedate_to_datetime
        import datetime
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is not None:
            dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        delta = (dt - datetime.datetime.utcnow()).total_seconds()
        return max(0.0, delta)
    except Exception:
        return None


async def honor_retry_after(response: httpx.Response, max_wait: float = 60.0) -> bool:
    """
    Inspect a response for Retry-After and sleep that long (capped).
    Returns True if a wait happened (caller should retry), False otherwise.
    """
    if response.status_code not in (429, 503):
        return False
    delay = parse_retry_after(response.headers.get("retry-after"))
    if delay is None:
        return False
    delay = min(delay, max_wait)
    if delay > 0:
        host = urllib.parse.urlparse(str(response.url)).netloc
        logger.info("honoring_retry_after", host=host, seconds=delay)
        await asyncio.sleep(delay)
    return True


# ---------------------------------------------------------------------------
# Combined: pre-request hook to call before every outbound HTTP request
# ---------------------------------------------------------------------------

async def pre_request(url: str, *, jitter_min: int = 200, jitter_max: int = 1500) -> bool:
    """
    Call before any outbound scraper request. Returns False if robots.txt
    explicitly disallows the path (caller should skip). True means proceed.

    The pacing is composed in this order:
      1. Check robots.txt — early exit if disallowed
      2. Honor crawl-delay if specified
      3. Apply per-domain budget
      4. Apply jitter
    """
    allowed, crawl_delay = await robots_check(url)
    if not allowed:
        logger.info("robots_disallow", url=url)
        return False
    if crawl_delay > 0:
        await asyncio.sleep(min(crawl_delay, 5.0))
    await domain_budget(url)
    await jitter(jitter_min, jitter_max)
    return True
