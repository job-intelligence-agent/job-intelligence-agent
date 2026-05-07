"""
Reddit signal — engagement-weighted post count mentioning a skill in
curated, domain-relevant subreddits.

Source: Reddit's public JSON endpoints (no OAuth). Specifically:
  https://www.reddit.com/r/{subreddit}/search.json?q=...

Why curated, not aggressive:
  - Reddit-wide search is too noisy: name collisions everywhere ("Rust" the
    chemical, "Python" the snake), low-quality posts dominate, etc.
  - Constraining to domain-relevant subreddits filters to practitioner
    discussion. r/cybersecurity and r/AskNetsec for security; r/ExperiencedDevs
    for software; r/datascience for data science, etc.
  - Score-weighting (upvotes / age) reduces spam noise without throwing out
    rising-star posts that haven't accumulated upvotes yet.

Tone: precise, low-volume. We never store raw post content. We only request
≤5 subreddits per skill, ≤25 posts per subreddit, per call. Cached 24h.
"""
from __future__ import annotations

import datetime
import urllib.parse
from typing import Any, Optional

import httpx

from services.external_signals.cache import get_or_fetch
from services.logger import get_logger

logger = get_logger("external_signals.reddit")

# Curated subreddit allowlist per JIA professional domain. Map keys must
# match values from services.domain_classifier. Shorter lists are
# intentional — we want signal, not breadth.
DOMAIN_SUBREDDITS: dict[str, list[str]] = {
    "cybersecurity": [
        "cybersecurity", "AskNetsec", "blueteamsec", "netsec", "ExperiencedDevs",
    ],
    "software_engineering": [
        "ExperiencedDevs", "cscareerquestions", "programming",
    ],
    "data_science": [
        "datascience", "MachineLearning", "learnmachinelearning",
    ],
    "devops": [
        "devops", "sre", "kubernetes",
    ],
    "data_engineering": [
        "dataengineering", "datascience",
    ],
    "finance": [
        "FinancialCareers", "quant",
    ],
    # Default: a generalist career discussion sub. Keep tiny.
    "general": ["cscareerquestions"],
}

_USER_AGENT = "JIA/1.0 (job-intelligence-agent; precise low-volume reader)"


async def fetch_skill_signal(
    skill: str,
    domain: Optional[str] = None,
    weeks: int = 12,
) -> dict[str, Any]:
    """
    Engagement-weighted weekly post counts. `domain` selects the subreddit
    allowlist; falls back to "general" when None or unrecognised.
    """
    domain_key = domain if domain in DOMAIN_SUBREDDITS else "general"
    return await get_or_fetch(
        source="reddit",
        key=f"{skill.lower()}:{domain_key}:{weeks}",
        fetcher=lambda: _fetch(skill, domain_key, weeks),
        ttl_hours=24.0,
        fail_value={
            "skill": skill, "source": "reddit", "domain": domain_key,
            "weeks": [], "counts": [], "total": 0, "error": "fetch_failed",
        },
    )


async def _fetch(skill: str, domain: str, weeks: int) -> dict[str, Any]:
    subs = DOMAIN_SUBREDDITS.get(domain, DOMAIN_SUBREDDITS["general"])
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(weeks=weeks)
    cutoff_ts = cutoff.timestamp()

    counts_by_week: dict[datetime.date, float] = {}
    raw_total = 0

    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
        for sub in subs:
            params = {
                "q": skill,
                "restrict_sr": "1",
                "sort": "new",
                "limit": "25",   # tiny per-call budget — be polite
                "t": "year",
            }
            url = (
                f"https://www.reddit.com/r/{sub}/search.json?"
                + urllib.parse.urlencode(params)
            )
            try:
                resp = await client.get(url, headers={"User-Agent": _USER_AGENT})
                if resp.status_code != 200:
                    logger.debug("reddit_sub_skipped", sub=sub, status=resp.status_code)
                    continue
                data = resp.json()
            except Exception as e:
                logger.debug("reddit_sub_error", sub=sub, error=str(e))
                continue

            children = (data.get("data") or {}).get("children") or []
            for c in children:
                d = c.get("data", {}) or {}
                created = d.get("created_utc")
                if not created or created < cutoff_ts:
                    continue
                # Engagement weight: upvote-score per day-of-age, capped.
                score = max(0, int(d.get("score") or 0))
                age_days = max(
                    1.0,
                    (datetime.datetime.utcnow().timestamp() - created) / 86400.0,
                )
                weight = min(10.0, 1.0 + score / age_days / 10.0)

                dt = datetime.datetime.utcfromtimestamp(created)
                monday = (dt - datetime.timedelta(days=dt.weekday())).date()
                counts_by_week[monday] = counts_by_week.get(monday, 0.0) + weight
                raw_total += 1

    weeks_sorted = sorted(counts_by_week.keys())
    return {
        "skill": skill,
        "source": "reddit",
        "domain": domain,
        "weeks": [w.isoformat() for w in weeks_sorted],
        "counts": [round(counts_by_week[w], 1) for w in weeks_sorted],
        "total": raw_total,
    }
