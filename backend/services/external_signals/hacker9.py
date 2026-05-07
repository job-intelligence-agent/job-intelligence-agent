"""
Hacker9 signal — security-news article count for a skill, bucketed weekly.

Source: hacker9.com WordPress search RSS feed.
Endpoint: https://www.hacker9.com/?s={query}&feed=rss2

Why Hacker9:
  - Independent cybersecurity-news outlet covering daily developments,
    tutorials, and tooling. Practitioner-leaning audience.
  - Domain-specific — high signal for security skills (siem, threat hunting,
    incident response, OSCP, etc.); near-zero for non-security skills,
    which is truthful behaviour, not a bug.
  - WordPress-style search RSS is a standard, no-auth way to query.

Caveats:
  - Single-domain perspective on cybersecurity coverage; should not be
    treated as the global view, just one practitioner-trusted source.
  - Search relevance varies; we count any item the WordPress search returns.
"""
from __future__ import annotations

import datetime
import re
import urllib.parse
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from services.external_signals.cache import get_or_fetch
from services.logger import get_logger

logger = get_logger("external_signals.hacker9")

_USER_AGENT = "JIA/1.0 (job-intelligence-agent)"


async def fetch_skill_signal(skill: str, weeks: int = 12) -> dict[str, Any]:
    return await get_or_fetch(
        source="hacker9",
        key=f"{skill.lower()}:{weeks}",
        fetcher=lambda: _fetch(skill, weeks),
        ttl_hours=24.0,
        fail_value={
            "skill": skill, "source": "hacker9",
            "weeks": [], "counts": [], "total": 0, "error": "fetch_failed",
        },
    )


async def _fetch(skill: str, weeks: int) -> dict[str, Any]:
    query = urllib.parse.quote(skill)
    url = f"https://www.hacker9.com/?s={query}&feed=rss2"

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(12.0),
        follow_redirects=True,
    ) as client:
        resp = await client.get(url, headers={"User-Agent": _USER_AGENT})
        if resp.status_code != 200:
            return {
                "skill": skill, "source": "hacker9",
                "weeks": [], "counts": [], "total": 0,
                "note": f"http_{resp.status_code}",
            }
        body = resp.text

    cutoff = datetime.datetime.utcnow() - datetime.timedelta(weeks=weeks)
    counts_by_week: dict[datetime.date, int] = {}
    total = 0

    # Walk each <item> block individually so we only pick up item-level
    # pubDates (avoids picking up the channel-level lastBuildDate).
    for item_block in re.finditer(
        r"<item[\s>](.*?)</item>", body, flags=re.DOTALL
    ):
        block = item_block.group(1)
        date_match = re.search(r"<pubDate>([^<]+)</pubDate>", block)
        if not date_match:
            continue
        try:
            dt = parsedate_to_datetime(date_match.group(1))
            if dt.tzinfo is not None:
                dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        except (ValueError, TypeError):
            continue
        if dt < cutoff:
            continue
        monday = (dt - datetime.timedelta(days=dt.weekday())).date()
        counts_by_week[monday] = counts_by_week.get(monday, 0) + 1
        total += 1

    weeks_sorted = sorted(counts_by_week.keys())
    return {
        "skill": skill,
        "source": "hacker9",
        "weeks": [w.isoformat() for w in weeks_sorted],
        "counts": [counts_by_week[w] for w in weeks_sorted],
        "total": total,
    }
