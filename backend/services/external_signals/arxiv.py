"""
arXiv signal — research paper count mentioning a skill, bucketed weekly.

Source: arXiv API (export.arxiv.org/api/query, free, no auth).
Endpoint: http://export.arxiv.org/api/query

Why arXiv:
  - Best leading indicator for emerging research skills (LLM, retrieval, RL,
    differential privacy, etc.) before they hit hiring or HN.
  - Distinguishes "academic interest" from "practitioner adoption" — this
    plus GitHub plus HN plus Hiring gives a 4-axis view of any skill.
  - Free, official, well-behaved.

Caveats:
  - arXiv response is Atom XML, not JSON.
  - Many JIA skills aren't research-y (e.g. "kubernetes", "incident response")
    so this returns near-zero for them — that's truthful.
"""
from __future__ import annotations

import datetime
import re
import urllib.parse
from typing import Any

import httpx

from services.external_signals.cache import get_or_fetch
from services.logger import get_logger

logger = get_logger("external_signals.arxiv")

# arxiv issues a permanent HTTP→HTTPS redirect, and httpx does not follow
# redirects by default. Use HTTPS directly so we never depend on the redirect.
_API = "https://export.arxiv.org/api/query"
_USER_AGENT = "JIA/1.0 (job-intelligence-agent)"


async def fetch_skill_signal(skill: str, weeks: int = 12) -> dict[str, Any]:
    return await get_or_fetch(
        source="arxiv",
        key=f"{skill.lower()}:{weeks}",
        fetcher=lambda: _fetch(skill, weeks),
        ttl_hours=48.0,   # arXiv updates slowly — 2-day cache is fine
        fail_value={
            "skill": skill, "source": "arxiv",
            "weeks": [], "counts": [], "total": 0, "error": "fetch_failed",
        },
    )


async def _fetch(skill: str, weeks: int) -> dict[str, Any]:
    # Quote multi-word skills for phrase match in title/abstract.
    quoted = f'"{skill}"' if " " in skill else skill
    search_query = f"ti:{quoted} OR abs:{quoted}"
    params = {
        "search_query": search_query,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "max_results": "200",
    }
    url = f"{_API}?{urllib.parse.urlencode(params)}"

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(15.0),
        follow_redirects=True,
    ) as client:
        resp = await client.get(url, headers={"User-Agent": _USER_AGENT})
        resp.raise_for_status()
        body = resp.text

    cutoff = datetime.datetime.utcnow() - datetime.timedelta(weeks=weeks)
    counts_by_week: dict[datetime.date, int] = {}

    # Atom XML — pull <published> dates with regex (avoids xml dep).
    # Format: 2024-09-15T18:23:45Z
    for match in re.finditer(r"<published>([^<]+)</published>", body):
        try:
            dt = datetime.datetime.fromisoformat(match.group(1).replace("Z", "+00:00"))
            dt = dt.replace(tzinfo=None)
        except (ValueError, TypeError):
            continue
        if dt < cutoff:
            continue
        monday = (dt - datetime.timedelta(days=dt.weekday())).date()
        counts_by_week[monday] = counts_by_week.get(monday, 0) + 1

    weeks_sorted = sorted(counts_by_week.keys())
    total = sum(counts_by_week.values())
    return {
        "skill": skill,
        "source": "arxiv",
        "weeks": [w.isoformat() for w in weeks_sorted],
        "counts": [counts_by_week[w] for w in weeks_sorted],
        "total": total,
    }
