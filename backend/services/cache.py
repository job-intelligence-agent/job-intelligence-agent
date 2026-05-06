import hashlib
import json
import datetime
from typing import Any, Optional


def prompt_version_hash(prompt_template: str) -> str:
    return hashlib.sha256(prompt_template.encode()).hexdigest()


def is_cache_valid(
    entry: dict,
    current_model: str,
    current_prompt_hash: str,
    ttl_days: Optional[int] = None,
) -> bool:
    if entry.get("model_name") != current_model:
        return False
    if entry.get("prompt_version_hash") != current_prompt_hash:
        return False
    if ttl_days is not None:
        created = datetime.datetime.fromisoformat(entry["created_at"])
        if (datetime.datetime.utcnow() - created).days > ttl_days:
            return False
    return True
