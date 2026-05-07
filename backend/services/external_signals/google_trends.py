"""
Google Trends signal — relative search interest over time.

Source: pytrends (unofficial pypi wrapper around the public Google Trends
endpoints). Imported lazily so the dependency is optional.

Why pytrends:
  - Google has no official Trends API.
  - pytrends is the best-maintained unofficial client.
  - Returns weekly interest scores (0-100, relative).

Caveats:
  - Unofficial. Can break when Google changes endpoints. We must fail soft.
  - Rate-limited aggressively: ~5 requests / 60s before 429.
  - "Relative" scoring means we can't compare absolute volume across skills,
    only trajectory.

Mitigation:
  - 24h cache per (skill, weeks) tuple
  - Per-call timeout 12s, total 1 retry
  - When pytrends throws (rate limit, network, parse), return empty signal.
"""
from __future__ import annotations

import asyncio
import datetime
from typing import Any

from services.external_signals.cache import get_or_fetch
from services.logger import get_logger

logger = get_logger("external_signals.google_trends")


async def fetch_skill_signal(skill: str, weeks: int = 12) -> dict[str, Any]:
    return await get_or_fetch(
        source="google_trends",
        key=f"{skill.lower()}:{weeks}",
        fetcher=lambda: _fetch(skill, weeks),
        ttl_hours=24.0,
        fail_value={
            "skill": skill, "source": "google_trends",
            "weeks": [], "scores": [], "total": 0, "error": "fetch_failed",
        },
    )


async def _fetch(skill: str, weeks: int) -> dict[str, Any]:
    # pytrends is sync; run in thread to avoid blocking the event loop.
    def _sync_fetch() -> dict[str, Any]:
        try:
            from pytrends.request import TrendReq  # type: ignore
        except ImportError:
            logger.info("pytrends_not_installed — google_trends signal disabled")
            return {
                "skill": skill, "source": "google_trends",
                "weeks": [], "scores": [], "total": 0,
                "error": "pytrends_not_installed",
            }

        try:
            timeframe = f"today {min(weeks, 52)}-w"
            pytrends = TrendReq(hl="en-US", tz=0, timeout=(8, 12))
            pytrends.build_payload([skill], timeframe=timeframe, geo="")
            df = pytrends.interest_over_time()
            if df is None or df.empty:
                return {
                    "skill": skill, "source": "google_trends",
                    "weeks": [], "scores": [], "total": 0,
                }
            # df has datetime index, columns include the skill name.
            weeks_iso: list[str] = []
            scores: list[int] = []
            for idx, row in df.iterrows():
                # idx may be a pandas Timestamp
                try:
                    week = idx.date().isoformat()
                except AttributeError:
                    week = str(idx)
                weeks_iso.append(week)
                scores.append(int(row[skill]) if skill in row else 0)
            return {
                "skill": skill,
                "source": "google_trends",
                "weeks": weeks_iso,
                "scores": scores,
                "total": int(sum(scores)),
            }
        except Exception as e:
            logger.warning("google_trends_failed", skill=skill, error=str(e))
            return {
                "skill": skill, "source": "google_trends",
                "weeks": [], "scores": [], "total": 0,
                "error": str(e)[:200],
            }

    return await asyncio.to_thread(_sync_fetch)
