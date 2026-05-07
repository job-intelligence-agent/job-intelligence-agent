"""
GitHub signal — repository creation count by topic/keyword, bucketed weekly.

Source: GitHub Search API (free for unauthenticated, 10 req/min limit).
Endpoint: https://api.github.com/search/repositories

Authentication: optional. If GITHUB_TOKEN is set in env, use it for the
higher 30 req/min rate. Otherwise fall back to unauthenticated 10/min.

Why GitHub:
  - "Repos created mentioning X" is the most concrete adoption signal:
    people don't just talk about a skill, they BUILD with it.
  - Strong leading indicator for tools/frameworks before hiring catches up.
  - Free, official API, well-behaved.
"""
from __future__ import annotations

import asyncio
import datetime
import os
import time
import urllib.parse
from typing import Any

import httpx

from services.external_signals.cache import get_or_fetch
from services.logger import get_logger

logger = get_logger("external_signals.github")

_API = "https://api.github.com/search/repositories"
_USER_AGENT = "JIA/1.0 (job-intelligence-agent)"

# Process-wide pacing for GitHub Search:
#   - Unauthenticated: 10 req/min (1 every 6s)
#   - Authenticated: 30 req/min (1 every 2s)
# A semaphore size of 1 enforces strictly serial calls; the sleep below
# adds the per-call delay. Together they keep us well under the budget
# regardless of concurrent fan-out at the aggregator level.
_GH_LOCK = asyncio.Lock()
_LAST_CALL_AT: float = 0.0


def _min_gap_seconds() -> float:
    return 2.5 if os.getenv("GITHUB_TOKEN") else 6.5


async def fetch_skill_signal(skill: str, weeks: int = 12) -> dict[str, Any]:
    return await get_or_fetch(
        source="github",
        key=f"{skill.lower()}:{weeks}",
        fetcher=lambda: _fetch(skill, weeks),
        ttl_hours=24.0,
        fail_value={
            "skill": skill, "source": "github",
            "weeks": [], "counts": [], "total": 0, "error": "fetch_failed",
        },
    )


async def _fetch(skill: str, weeks: int) -> dict[str, Any]:
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(weeks=weeks)
    cutoff_iso = cutoff.date().isoformat()

    # Use GitHub's `created:>` qualifier and topic search.
    # Quote multi-word skills to match as a phrase.
    q = f'"{skill}"' if " " in skill else skill
    query = f"{q} created:>{cutoff_iso}"

    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "application/vnd.github+json",
    }
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    # Pull up to 100 results per page, only first page (top results).
    # We're after a SIGNAL, not a complete census.
    url = f"{_API}?q={urllib.parse.quote(query)}&sort=created&order=desc&per_page=100"

    # Pace GitHub calls: enforce min_gap seconds between requests across
    # the whole process. Without this, parallel fan-out hits 403 fast.
    global _LAST_CALL_AT
    async with _GH_LOCK:
        now = time.time()
        gap = _min_gap_seconds()
        wait = (_LAST_CALL_AT + gap) - now
        if wait > 0:
            await asyncio.sleep(wait)
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
            resp = await client.get(url, headers=headers)
        _LAST_CALL_AT = time.time()
        if resp.status_code == 403:
            # Still rate-limited despite pacing — fail soft.
            return {
                "skill": skill, "source": "github",
                "weeks": [], "counts": [], "total": 0,
                "error": "rate_limited",
            }
        resp.raise_for_status()
        data = resp.json()

    items = data.get("items", []) or []
    counts_by_week: dict[datetime.date, int] = {}
    for item in items:
        created = item.get("created_at")
        if not created:
            continue
        try:
            dt = datetime.datetime.fromisoformat(created.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            continue
        monday = (dt.replace(tzinfo=None) - datetime.timedelta(days=dt.weekday())).date()
        counts_by_week[monday] = counts_by_week.get(monday, 0) + 1

    weeks_sorted = sorted(counts_by_week.keys())
    return {
        "skill": skill,
        "source": "github",
        "weeks": [w.isoformat() for w in weeks_sorted],
        "counts": [counts_by_week[w] for w in weeks_sorted],
        "total": data.get("total_count", 0),
    }
