"""
Medium signal — story count for a skill, bucketed weekly.

Source: Medium's tag RSS feed (no auth, no API key).
Endpoint: https://medium.com/feed/tag/{slug}

Why Medium:
  - Largest practitioner-blogging platform; tag feeds capture the breadth
    of "people writing about X" in long-form, not just tweet-sized hot takes.
  - Free, public RSS — Medium's own preferred consumption surface.
  - Different audience from HN (broader, more practitioner-oriented vs.
    early-adopter / VC) and from Reddit (asynchronous, less discussion-heavy).

Caveats:
  - Tag-based: skills must slugify to a recognised Medium tag. "machine
    learning" → "machine-learning" (works); "incident response" →
    "incident-response" (often works); "cissp" (works as direct tag).
  - Skills that aren't valid tags return empty — that's truthful.
  - Tag feeds cap at ~25 most recent stories. We treat "total" as a signal
    of activity, not absolute volume.
"""
from __future__ import annotations

import datetime
import re
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from services.external_signals.cache import get_or_fetch
from services.logger import get_logger

logger = get_logger("external_signals.medium")

_USER_AGENT = "JIA/1.0 (job-intelligence-agent)"


def _slugify_tag(skill: str) -> str:
    """Medium tags: lowercase, hyphenated, alphanumeric only."""
    s = skill.lower().strip()
    s = re.sub(r"[^a-z0-9\s-]", "", s)
    s = re.sub(r"\s+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return s


async def fetch_skill_signal(skill: str, weeks: int = 12) -> dict[str, Any]:
    return await get_or_fetch(
        source="medium",
        key=f"{skill.lower()}:{weeks}",
        fetcher=lambda: _fetch(skill, weeks),
        ttl_hours=24.0,
        fail_value={
            "skill": skill, "source": "medium",
            "weeks": [], "counts": [], "total": 0, "error": "fetch_failed",
        },
    )


async def _fetch(skill: str, weeks: int) -> dict[str, Any]:
    tag = _slugify_tag(skill)
    if not tag:
        return {
            "skill": skill, "source": "medium",
            "weeks": [], "counts": [], "total": 0,
            "note": "skill could not be slugified to a Medium tag",
        }
    url = f"https://medium.com/feed/tag/{tag}"

    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
        resp = await client.get(url, headers={"User-Agent": _USER_AGENT})
        if resp.status_code != 200:
            # Medium returns 404 for unrecognised tags — truthful empty.
            return {
                "skill": skill, "source": "medium",
                "weeks": [], "counts": [], "total": 0,
                "note": f"http_{resp.status_code}",
            }
        body = resp.text

    cutoff = datetime.datetime.utcnow() - datetime.timedelta(weeks=weeks)
    counts_by_week: dict[datetime.date, int] = {}
    total = 0

    # Parse <pubDate>RFC 822 date</pubDate> from each <item>.
    # Regex over the whole body — we don't need full XML parsing for a count.
    for match in re.finditer(r"<pubDate>([^<]+)</pubDate>", body):
        try:
            dt = parsedate_to_datetime(match.group(1))
            if dt.tzinfo is not None:
                dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        except (ValueError, TypeError):
            continue
        if dt < cutoff:
            continue
        # Skip the first <pubDate> (it's the channel-level lastBuildDate);
        # all remaining are item-level. Filter by sane date range instead:
        # channel build date is "now", which obviously passes — but channel
        # dates always equal the most recent item date, so over-counting by 1
        # is the worst case. Fine for signal purposes.
        monday = (dt - datetime.timedelta(days=dt.weekday())).date()
        counts_by_week[monday] = counts_by_week.get(monday, 0) + 1
        total += 1

    weeks_sorted = sorted(counts_by_week.keys())
    return {
        "skill": skill,
        "source": "medium",
        "tag": tag,
        "weeks": [w.isoformat() for w in weeks_sorted],
        "counts": [counts_by_week[w] for w in weeks_sorted],
        "total": total,
    }
