"""
LLM output cache — every cached result stores model_name + prompt_version_hash.
Cache miss triggered by: model change, prompt change, or TTL expiry.

TTL policy (from brief):
  - Displacement scores: 30 days
  - Resume parse:        permanent (until new resume uploaded)
  - Taxonomy:            permanent (until skills.json modified)
"""
import hashlib
import json
import datetime
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from models.llm_cache import LLMCache
from services.logger import get_logger

logger = get_logger("cache")

# TTL constants
TTL_DISPLACEMENT_DAYS = 30
TTL_PERMANENT = None


# ---------------------------------------------------------------------------
# Key builders
# ---------------------------------------------------------------------------

def prompt_version_hash(prompt_template: str) -> str:
    """SHA256 of the prompt template — changes when prompt wording changes."""
    return hashlib.sha256(prompt_template.encode()).hexdigest()


def content_key(content: str) -> str:
    """SHA256 of the input content — used as the primary cache lookup key."""
    return hashlib.sha256(content.encode()).hexdigest()


def make_cache_key(operation: str, input_hash: str) -> str:
    """Namespaced cache key: operation:sha256(input)."""
    return hashlib.sha256(f"{operation}:{input_hash}".encode()).hexdigest()


# ---------------------------------------------------------------------------
# Read / write
# ---------------------------------------------------------------------------

async def get(
    db: AsyncSession,
    cache_key: str,
    model_name: str,
    prompt_hash: str,
    ttl_days: Optional[int] = TTL_PERMANENT,
) -> Optional[Any]:
    """
    Fetch a cached LLM result. Returns None on any cache miss:
      - key not found
      - model_name mismatch
      - prompt_version_hash mismatch
      - TTL expired
    """
    result = await db.execute(
        select(LLMCache).where(LLMCache.cache_key == cache_key)
    )
    entry: Optional[LLMCache] = result.scalar_one_or_none()

    if entry is None:
        logger.debug("cache_miss", cache_key=cache_key[:16], reason="not_found")
        return None

    if entry.model_name != model_name:
        logger.info(
            "cache_miss",
            cache_key=cache_key[:16],
            reason="model_changed",
            stored=entry.model_name,
            current=model_name,
        )
        await _delete(db, cache_key)
        return None

    if entry.prompt_version_hash != prompt_hash:
        logger.info(
            "cache_miss",
            cache_key=cache_key[:16],
            reason="prompt_changed",
        )
        await _delete(db, cache_key)
        return None

    if ttl_days is not None:
        age_days = (datetime.datetime.utcnow() - entry.created_at).days
        if age_days > ttl_days:
            logger.info(
                "cache_miss",
                cache_key=cache_key[:16],
                reason="ttl_expired",
                age_days=age_days,
                ttl_days=ttl_days,
            )
            await _delete(db, cache_key)
            return None

    logger.debug("cache_hit", cache_key=cache_key[:16])
    return json.loads(entry.value_json)


async def set(
    db: AsyncSession,
    cache_key: str,
    value: Any,
    model_name: str,
    prompt_hash: str,
    ttl_days: Optional[int] = TTL_PERMANENT,
) -> None:
    """Write or overwrite a cache entry."""
    expires_at = (
        datetime.datetime.utcnow() + datetime.timedelta(days=ttl_days)
        if ttl_days is not None
        else None
    )

    # Upsert: delete existing then insert
    await _delete(db, cache_key)

    entry = LLMCache(
        cache_key=cache_key,
        model_name=model_name,
        prompt_version_hash=prompt_hash,
        value_json=json.dumps(value),
        created_at=datetime.datetime.utcnow(),
        expires_at=expires_at,
    )
    db.add(entry)
    await db.commit()
    logger.debug("cache_written", cache_key=cache_key[:16], ttl_days=ttl_days)


async def invalidate_resume_cache(db: AsyncSession, resume_id: int) -> None:
    """Call when a new resume is uploaded — wipes all resume parse cache entries."""
    prefix_key = make_cache_key("resume_parse", str(resume_id))
    await _delete(db, prefix_key)
    logger.info("cache_invalidated", operation="resume_parse", resume_id=resume_id)


async def _delete(db: AsyncSession, cache_key: str) -> None:
    await db.execute(delete(LLMCache).where(LLMCache.cache_key == cache_key))
    await db.commit()


# ---------------------------------------------------------------------------
# Sync helper for non-async contexts (taxonomy cache check)
# ---------------------------------------------------------------------------

def taxonomy_hash(taxonomy_path: str) -> str:
    """Hash of taxonomy/skills.json — cache invalidated when file changes."""
    try:
        with open(taxonomy_path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except FileNotFoundError:
        return "missing"
