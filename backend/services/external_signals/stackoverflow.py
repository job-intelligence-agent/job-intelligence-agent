"""
Stack Overflow signal — question count for a skill (as a tag), bucketed weekly.

Source: Stack Exchange API (api.stackexchange.com, free, generous quota).
Endpoint: /2.3/questions

Why SO Q&A volume:
  - Questions tagged with a skill = people actively struggling with it.
  - Most direct measure of practitioner activity for technical skills.
  - Free, official, reliable API.

Caveat: many JIA skills aren't valid SO tags (e.g. "incident response",
"compliance"). For those, this returns zero — that's truthful, not a bug.
"""
from __future__ import annotations

import datetime
import urllib.parse
from typing import Any

import httpx

from services.external_signals.cache import get_or_fetch
from services.logger import get_logger

logger = get_logger("external_signals.stackoverflow")

_API = "https://api.stackexchange.com/2.3/questions"
_USER_AGENT = "JIA/1.0 (job-intelligence-agent)"


def _slugify_tag(skill: str) -> str:
    """SO tags are lowercase, hyphen-separated. 'machine learning' → 'machine-learning'."""
    return skill.lower().strip().replace(" ", "-")


async def fetch_skill_signal(skill: str, weeks: int = 12) -> dict[str, Any]:
    return await get_or_fetch(
        source="stackoverflow",
        key=f"{skill.lower()}:{weeks}",
        fetcher=lambda: _fetch(skill, weeks),
        ttl_hours=24.0,
        fail_value={
            "skill": skill, "source": "stackoverflow",
            "weeks": [], "counts": [], "total": 0, "error": "fetch_failed",
        },
    )


async def _fetch(skill: str, weeks: int) -> dict[str, Any]:
    tag = _slugify_tag(skill)
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(weeks=weeks)
    cutoff_ts = int(cutoff.timestamp())

    # The /questions endpoint: filter by tag, fromdate epoch.
    # `pagesize=100` is the max per page; we only fetch first page (signal-level).
    params = {
        "site": "stackoverflow",
        "tagged": tag,
        "fromdate": str(cutoff_ts),
        "order": "desc",
        "sort": "creation",
        "pagesize": "100",
    }
    url = f"{_API}?{urllib.parse.urlencode(params)}"

    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
        resp = await client.get(url, headers={"User-Agent": _USER_AGENT})
        if resp.status_code != 200:
            return {
                "skill": skill, "source": "stackoverflow",
                "weeks": [], "counts": [], "total": 0,
                "error": f"http_{resp.status_code}",
            }
        data = resp.json()

    items = data.get("items", []) or []
    counts_by_week: dict[datetime.date, int] = {}
    for q in items:
        ts = q.get("creation_date")
        if not ts:
            continue
        dt = datetime.datetime.utcfromtimestamp(ts)
        monday = (dt - datetime.timedelta(days=dt.weekday())).date()
        counts_by_week[monday] = counts_by_week.get(monday, 0) + 1

    weeks_sorted = sorted(counts_by_week.keys())
    return {
        "skill": skill,
        "source": "stackoverflow",
        "weeks": [w.isoformat() for w in weeks_sorted],
        "counts": [counts_by_week[w] for w in weeks_sorted],
        "total": len(items),
    }
