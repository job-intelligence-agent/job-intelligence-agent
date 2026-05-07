"""
External-signal aggregator — fan out per-skill calls to every enabled
source concurrently, collect results, return a unified shape.

Sources are independently toggleable via env vars (default: all enabled
except google_trends which depends on optional pytrends):

  JIA_SIGNAL_HACKERNEYS=1     # default on
  JIA_SIGNAL_GITHUB=1         # default on
  JIA_SIGNAL_STACKOVERFLOW=1  # default on
  JIA_SIGNAL_ARXIV=1          # default on
  JIA_SIGNAL_REDDIT=1         # default on
  JIA_SIGNAL_PACKAGES=1       # default on
  JIA_SIGNAL_GOOGLE_TRENDS=0  # default off (unofficial dep)

A failed source never blocks the others — each is wrapped in its own
try/except. The aggregator's contract is "best-effort multi-source view".
"""
from __future__ import annotations

import asyncio
import os
from typing import Any, Optional

from services.external_signals import (
    arxiv, github, hackernews, package_registries, reddit, stackoverflow,
    google_trends, medium, hacker9,
)
from services.logger import get_logger

logger = get_logger("external_signals.aggregator")


def _enabled(name: str, default: str = "1") -> bool:
    return os.getenv(f"JIA_SIGNAL_{name}", default).lower() in ("1", "true", "yes")


async def fetch_all_for_skill(
    skill: str,
    domain: Optional[str] = None,
    weeks: int = 12,
) -> dict[str, Any]:
    """
    Concurrently fetch all enabled signals for a single skill.
    Returns a dict keyed by source name; sources that error or are disabled
    are simply absent from the result.
    """
    tasks: list[tuple[str, Any]] = []

    if _enabled("HACKERNEYS"):
        tasks.append(("hackernews", hackernews.fetch_skill_signal(skill, weeks)))
    if _enabled("GITHUB"):
        tasks.append(("github", github.fetch_skill_signal(skill, weeks)))
    if _enabled("STACKOVERFLOW"):
        tasks.append(("stackoverflow", stackoverflow.fetch_skill_signal(skill, weeks)))
    if _enabled("ARXIV"):
        tasks.append(("arxiv", arxiv.fetch_skill_signal(skill, weeks)))
    if _enabled("REDDIT"):
        tasks.append(("reddit", reddit.fetch_skill_signal(skill, domain, weeks)))
    if _enabled("PACKAGES"):
        tasks.append(("packages", package_registries.fetch_skill_signal(skill)))
    if _enabled("MEDIUM"):
        tasks.append(("medium", medium.fetch_skill_signal(skill, weeks)))
    if _enabled("HACKER9"):
        tasks.append(("hacker9", hacker9.fetch_skill_signal(skill, weeks)))
    if _enabled("GOOGLE_TRENDS", default="0"):
        tasks.append(("google_trends", google_trends.fetch_skill_signal(skill, weeks)))

    if not tasks:
        return {"skill": skill, "sources": {}, "note": "all sources disabled"}

    results = await asyncio.gather(
        *(t[1] for t in tasks), return_exceptions=True
    )

    sources_data: dict[str, Any] = {}
    for (name, _), result in zip(tasks, results):
        if isinstance(result, Exception):
            logger.warning(
                "aggregator_source_exception",
                source=name, skill=skill, error=str(result),
            )
            continue
        sources_data[name] = result

    return {
        "skill": skill,
        "domain": domain,
        "weeks_requested": weeks,
        "sources": sources_data,
    }


async def fetch_all_for_skills(
    skills: list[str],
    domain: Optional[str] = None,
    weeks: int = 12,
    concurrency: int = 4,
) -> list[dict[str, Any]]:
    """
    Fetch signals for many skills with bounded concurrency. Defaults to 4
    concurrent skills × ~7 sources each = 28 in-flight calls max — enough
    to be fast, low enough to be polite to upstream APIs.
    """
    sem = asyncio.Semaphore(concurrency)

    async def _bounded(s: str) -> dict[str, Any]:
        async with sem:
            return await fetch_all_for_skill(s, domain, weeks)

    return await asyncio.gather(*(_bounded(s) for s in skills))
