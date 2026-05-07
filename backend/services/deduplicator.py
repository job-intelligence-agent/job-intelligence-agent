"""
Deduplication pipeline — three-layer strategy:

  Layer 1: exact hash (company|title|description SHA-256) — same job reposted
  Layer 2: within-batch identity hash (company|title) — same role different wording
  Layer 3: cross-source dedup — same role at same company from multiple scrapers

Async DB-backed. Called per-batch after each scraper completes.
Never marks a job duplicate in-place — returns a filtered list so the caller
decides whether to discard or merge.
"""
import hashlib
import re
from datetime import datetime, timezone, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.job import Job
from services.logger import get_logger

logger = get_logger("deduplicator")

CROSS_SOURCE_WINDOW_HOURS = 72
# Stale-job thresholds. If a (company, title) combination was first observed
# in an older scan, the current listing may be a refreshed/reposted role.
STALE_HIGH_CONF_DAYS = 7    # same description_hash older than 7 days → high-confidence stale
STALE_LOW_CONF_DAYS = 30    # same identity older than 30 days, different description → low-confidence stale


# ---------------------------------------------------------------------------
# Hash helpers
# ---------------------------------------------------------------------------

def exact_hash(company: str, title: str, description: str) -> str:
    """SHA-256 of normalised company|title|description."""
    raw = f"{_norm(company)}|{_norm(title)}|{description.strip()}"
    return hashlib.sha256(raw.encode()).hexdigest()


def content_hash(company: str, title: str, description: str) -> str:
    """Backward-compat alias for exact_hash."""
    return exact_hash(company, title, description)


def identity_hash(company: str, title: str) -> str:
    """Coarser hash — company + title only. Used for cross-source dedup."""
    raw = f"{_norm(company)}|{_norm(title)}"
    return hashlib.sha256(raw.encode()).hexdigest()


def is_duplicate(existing_hashes: set, job_hash: str) -> bool:
    """Simple in-memory check against a pre-loaded hash set."""
    return job_hash in existing_hashes


# ---------------------------------------------------------------------------
# Batch dedup — main entry point
# ---------------------------------------------------------------------------

async def deduplicate_batch(
    db: AsyncSession,
    jobs: list[dict],
    scan_id: int,
) -> list[dict]:
    """
    Filter `jobs` (raw dicts from scrapers) to remove duplicates.
    Returns only the jobs that should be inserted.

    Duplicate detection order:
      1. Within-batch exact hash collision
      2. DB exact match: description_hash already stored
      3. Cross-source: same identity_hash from a different source in the window
    """
    if not jobs:
        return []

    seen_exact: dict[str, dict] = {}
    seen_identity: dict[str, dict] = {}
    unique: list[dict] = []
    dup_count = 0

    all_hashes = [exact_hash(j["company"], j["title"], j.get("description", "")) for j in jobs]
    all_identities = [identity_hash(j["company"], j["title"]) for j in jobs]

    existing_exact = await _load_existing_exact(db, all_hashes)
    existing_identity = await _load_existing_identity(db, all_identities)

    for job in jobs:
        eh = exact_hash(job["company"], job["title"], job.get("description", ""))
        ih = identity_hash(job["company"], job["title"])
        source = job.get("source", "unknown")

        if eh in existing_exact:
            dup_count += 1
            logger.debug("duplicate_exact_db", company=job["company"], title=job["title"], source=source)
            continue

        if eh in seen_exact:
            dup_count += 1
            logger.debug("duplicate_exact_batch", company=job["company"], title=job["title"], source=source)
            continue

        if ih in existing_identity and existing_identity[ih] != source:
            dup_count += 1
            logger.debug(
                "duplicate_cross_source_db",
                company=job["company"],
                title=job["title"],
                source=source,
                existing_source=existing_identity[ih],
            )
            continue

        if ih in seen_identity:
            existing = seen_identity[ih]
            existing_source = existing.get("source")
            if existing_source == source:
                # Same source, same title+company — keep only one (the fresher)
                winner = _pick_fresher(existing, job)
                if winner is not job:
                    dup_count += 1
                    logger.debug(
                        "duplicate_same_source_batch",
                        company=job["company"],
                        title=job["title"],
                        source=source,
                    )
                    continue
                # Current job is fresher — evict earlier entry
                unique = [u for u in unique if identity_hash(u["company"], u["title"]) != ih]
                seen_identity[ih] = job
            elif existing_source != source:
                winner = _pick_fresher(existing, job)
                if winner is not job:
                    dup_count += 1
                    logger.debug(
                        "duplicate_cross_source_batch",
                        company=job["company"],
                        title=job["title"],
                        source=source,
                        kept_source=existing_source,
                    )
                    continue
                # This job is fresher — evict the earlier entry
                unique = [u for u in unique if identity_hash(u["company"], u["title"]) != ih]
                seen_identity[ih] = job

        seen_exact[eh] = job
        seen_identity.setdefault(ih, job)
        job["description_hash"] = eh
        unique.append(job)

    # Stale-flag pass: for jobs that survived dedup, check whether the
    # (company, title) combination has been seen before in OLDER scans.
    # If yes, this listing may be a repost — keep it but flag is_stale.
    await _flag_stale_repostings(db, unique)

    stale_count = sum(1 for j in unique if j.get("is_stale"))
    logger.info(
        "dedup_complete",
        scan_id=scan_id,
        input_count=len(jobs),
        unique_count=len(unique),
        duplicates_removed=dup_count,
        stale_flagged=stale_count,
    )
    return unique


async def _flag_stale_repostings(
    db: AsyncSession, jobs: list[dict]
) -> None:
    """
    For each job in `jobs` (already deduped within this batch), check whether
    a job with the same (company, title) was first observed >7 days ago.
    If yes, set is_stale=True and first_seen_at on the job dict (in-place).

    High-confidence stale: same description_hash older than 7 days.
    Low-confidence stale: same identity older than 30 days, different description.
    """
    if not jobs:
        return
    now = datetime.now(timezone.utc)
    high_cutoff = now - timedelta(days=STALE_HIGH_CONF_DAYS)
    low_cutoff = now - timedelta(days=STALE_LOW_CONF_DAYS)

    target_identities = {identity_hash(j["company"], j["title"]) for j in jobs}
    if not target_identities:
        return

    # Pull every prior occurrence of these identities, oldest-first, capped at
    # a reasonable window (anything older than the LOW threshold doesn't help
    # — we only care whether there exists *any* sighting older than the cutoff).
    result = await db.execute(
        select(
            Job.company,
            Job.title,
            Job.description_hash,
            Job.scraped_at,
            Job.first_seen_at,
        ).where(Job.scraped_at >= low_cutoff - timedelta(days=365))
    )
    rows = result.fetchall()

    # identity_hash → list[(scraped_at, description_hash, first_seen_at)]
    history: dict[str, list[tuple]] = {}
    for company, title, desc_hash, scraped_at, first_seen in rows:
        ih = identity_hash(company, title)
        if ih not in target_identities:
            continue
        history.setdefault(ih, []).append((scraped_at, desc_hash, first_seen))

    for job in jobs:
        ih = identity_hash(job["company"], job["title"])
        sightings = history.get(ih, [])
        if not sightings:
            continue

        # Determine first_seen across all prior sightings
        first_seen_candidates = [
            fs or sa for sa, _, fs in sightings if (fs or sa) is not None
        ]
        if not first_seen_candidates:
            continue
        earliest = min(first_seen_candidates)
        if earliest.tzinfo is None:
            earliest = earliest.replace(tzinfo=timezone.utc)

        current_desc_hash = job.get("description_hash")
        # High-confidence: identical description seen >7 days ago
        same_desc_old = any(
            (dh == current_desc_hash) and ((sa or fs) is not None) and
            (((sa.replace(tzinfo=timezone.utc) if sa.tzinfo is None else sa)
              if sa else fs) <= high_cutoff)
            for sa, dh, fs in sightings
        )
        # Low-confidence: any sighting >30 days ago with a different description
        diff_desc_very_old = any(
            (dh != current_desc_hash) and ((sa or fs) is not None) and
            (((sa.replace(tzinfo=timezone.utc) if sa.tzinfo is None else sa)
              if sa else fs) <= low_cutoff)
            for sa, dh, fs in sightings
        )

        if same_desc_old or diff_desc_very_old:
            job["is_stale"] = True
            job["first_seen_at"] = earliest.isoformat()
            logger.debug(
                "stale_flagged",
                company=job["company"],
                title=job["title"],
                first_seen=earliest.isoformat(),
                reason="same_desc_7d" if same_desc_old else "diff_desc_30d",
            )


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

async def _load_existing_exact(db: AsyncSession, hashes: list[str]) -> set[str]:
    if not hashes:
        return set()
    result = await db.execute(
        select(Job.description_hash).where(Job.description_hash.in_(hashes))
    )
    return {row[0] for row in result.fetchall()}


async def _load_existing_identity(
    db: AsyncSession, identity_hashes: list[str]
) -> dict[str, str]:
    """Returns {identity_hash: source} for recent matches found in DB."""
    if not identity_hashes:
        return {}
    cutoff = datetime.now(timezone.utc) - timedelta(hours=CROSS_SOURCE_WINDOW_HOURS)
    result = await db.execute(
        select(Job.source, Job.company, Job.title)
        .where(Job.scraped_at >= cutoff)
    )
    rows = result.fetchall()
    target_set = set(identity_hashes)
    ih_to_source: dict[str, str] = {}
    for source, company, title in rows:
        ih = identity_hash(company, title)
        if ih in target_set:
            ih_to_source.setdefault(ih, source)
    return ih_to_source


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _pick_fresher(a: dict, b: dict) -> dict:
    pa = _parse_iso(a.get("posted_at"))
    pb = _parse_iso(b.get("posted_at"))
    if pa and pb:
        return a if pa > pb else b
    if pa:
        return a
    return b


def _parse_iso(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower().strip())
