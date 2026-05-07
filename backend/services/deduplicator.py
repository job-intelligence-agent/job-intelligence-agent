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

    logger.info(
        "dedup_complete",
        scan_id=scan_id,
        input_count=len(jobs),
        unique_count=len(unique),
        duplicates_removed=dup_count,
    )
    return unique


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
