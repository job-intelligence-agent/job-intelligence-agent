"""
Hacker News signal — story counts mentioning a skill, bucketed by week.

Source: HN's Algolia Search API (public, no auth required).
Endpoint: https://hn.algolia.com/api/v1/search_by_date

Why HN:
  - Most active practitioner conversation outside Twitter/X
  - Free, official API with stable schema
  - Title-only matching avoids false positives from large comment threads
  - High signal for emerging tools (LangChain, Rust, eBPF) before they show
    up in job postings
"""
from __future__ import annotations

import datetime
import urllib.parse
from typing import Any

import httpx

from services.external_signals.cache import get_or_fetch
from services.logger import get_logger

logger = get_logger("external_signals.hackernews")

_API = "https://hn.algolia.com/api/v1/search_by_date"
_USER_AGENT = "JIA/1.0 (job-intelligence-agent; +https://github.com/yourorg/jia)"


async def fetch_skill_signal(skill: str, weeks: int = 12) -> dict[str, Any]:
    """
    Return weekly story counts for `skill` over the last `weeks` weeks.

    Shape:
      {
        "skill": "kubernetes",
        "source": "hackernews",
        "weeks": ["2026-04-22", ...],
        "counts": [3, 5, 7, ...],   # parallel to weeks
        "total": 42,
      }
    """
    return await get_or_fetch(
        source="hackernews",
        key=f"{skill.lower()}:{weeks}",
        fetcher=lambda: _fetch(skill, weeks),
        ttl_hours=6.0,        # HN is fast-moving — refresh every 6 hours
        fail_value={
            "skill": skill, "source": "hackernews",
            "weeks": [], "counts": [], "total": 0, "error": "fetch_failed",
        },
    )


async def _fetch(skill: str, weeks: int) -> dict[str, Any]:
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(weeks=weeks)
    cutoff_ts = int(cutoff.timestamp())

    # Title-only search reduces false positives. quote-wrap to keep multi-word
    # skills as a single phrase.
    quoted = f'"{skill}"' if " " in skill else skill
    params = {
        "query": quoted,
        "tags": "story",
        "numericFilters": f"created_at_i>{cutoff_ts}",
        "hitsPerPage": "1000",
        "restrictSearchableAttributes": "title",
    }
    url = f"{_API}?{urllib.parse.urlencode(params)}"

    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
        resp = await client.get(url, headers={"User-Agent": _USER_AGENT})
        resp.raise_for_status()
        data = resp.json()

    hits = data.get("hits", []) or []
    # Bucket by ISO week (Monday)
    counts_by_week: dict[datetime.date, int] = {}
    for h in hits:
        ts = h.get("created_at_i")
        if not ts:
            continue
        dt = datetime.datetime.utcfromtimestamp(ts)
        monday = (dt - datetime.timedelta(days=dt.weekday())).date()
        counts_by_week[monday] = counts_by_week.get(monday, 0) + 1

    weeks_sorted = sorted(counts_by_week.keys())
    return {
        "skill": skill,
        "source": "hackernews",
        "weeks": [w.isoformat() for w in weeks_sorted],
        "counts": [counts_by_week[w] for w in weeks_sorted],
        "total": len(hits),
    }
