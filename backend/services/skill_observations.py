"""
Skill observation persistence — writes one row per (skill, job) match into
the skill_observations table after every NLP run. Powers the real hiring
timeline (Phase 2) by accumulating cross-scan history grouped by the job's
posted_at week.

Why a separate table from `skills`:
  - `skills` is per-scan aggregate (frequency_pct in *that* scan).
  - `skill_observations` is per-mention atomic — lets us recompute weekly
    frequency over arbitrary date windows by counting rows.
"""
from __future__ import annotations

import datetime
from typing import Iterable, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from models.skill_observation import SkillObservation
from services.logger import get_logger

logger = get_logger("skill_observations")


def _week_start(dt: datetime.datetime) -> datetime.datetime:
    """ISO week start (Monday 00:00 UTC) for the given datetime."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    monday = dt - datetime.timedelta(days=dt.weekday())
    return monday.replace(hour=0, minute=0, second=0, microsecond=0)


async def record_observations(
    db: AsyncSession,
    scan_id: int,
    jobs: list[dict],
    canonical_skills_per_job: list[Iterable[str]],
) -> int:
    """
    Persist observations for one scan's worth of jobs.

    Args:
      jobs: list of job dicts (must have posted_at, optional company/source/external_id)
      canonical_skills_per_job: parallel list — per-job iterable of canonical skill
                                names that matched in that job.

    Returns the count of observations written. Failures are logged but never
    raised — observations are an analytics signal, not load-bearing for the
    pipeline. A failed batch loses one scan's worth of timeline data, that's it.
    """
    if len(jobs) != len(canonical_skills_per_job):
        logger.warning(
            "observation_size_mismatch",
            jobs=len(jobs),
            mentions=len(canonical_skills_per_job),
        )
        return 0

    now = datetime.datetime.utcnow()
    # Drop observations older than 18 months — long-open enterprise reqs
    # (sometimes 3-9 years stale) dilute the trending signal without adding
    # information about the *current* hiring market. 18 months keeps a
    # generous historical window while filtering the genuinely-ancient.
    obs_window_cutoff = now - datetime.timedelta(days=18 * 30)
    rows: list[SkillObservation] = []
    dropped_old = 0

    for job, skills in zip(jobs, canonical_skills_per_job):
        posted_at_raw = job.get("posted_at") or job.get("scraped_at")
        # If neither timestamp exists, fall back to "now" — better to have
        # an approximate observation than to drop the data.
        try:
            if isinstance(posted_at_raw, datetime.datetime):
                posted_at = posted_at_raw
            elif posted_at_raw:
                posted_at = datetime.datetime.fromisoformat(
                    str(posted_at_raw).replace("Z", "+00:00")
                )
            else:
                posted_at = now
        except (ValueError, TypeError):
            posted_at = now

        # Normalise to UTC-naive so comparisons against `obs_window_cutoff`
        # (which is naive datetime.utcnow()-based) don't crash. Some sources
        # return tz-aware datetimes; mixing the two raises TypeError.
        if posted_at.tzinfo is not None:
            posted_at = posted_at.astimezone(datetime.timezone.utc).replace(tzinfo=None)

        # Skip ancient postings — they're real but useless for trend signal.
        if posted_at < obs_window_cutoff:
            dropped_old += 1
            continue

        week = _week_start(posted_at)
        ext_id = str(job.get("external_id") or "") or None
        company = str(job.get("company") or "") or None
        source = str(job.get("source") or "") or None

        for canonical in set(skills):
            if not canonical:
                continue
            rows.append(SkillObservation(
                canonical_name=canonical,
                posted_at_week=week,
                job_external_id=ext_id,
                job_company=company,
                job_source=source,
                scan_id=scan_id,
                observed_at=now,
            ))

    if not rows:
        return 0

    try:
        db.add_all(rows)
        await db.commit()
        logger.info(
            "observations_recorded",
            scan_id=scan_id,
            count=len(rows),
            unique_skills=len({r.canonical_name for r in rows}),
            dropped_old_jobs=dropped_old,
        )
        return len(rows)
    except Exception as e:
        logger.warning("observation_write_failed", scan_id=scan_id, error=str(e))
        return 0
