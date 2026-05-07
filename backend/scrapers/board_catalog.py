"""
ATS board-catalog loader for Greenhouse + Lever.

Why this exists
---------------
The public Greenhouse and Lever job-board APIs are per-company endpoints —
neither platform exposes a global cross-company search. So "dynamic discovery"
in the way job aggregators (Indeed, Google Jobs) work is not architecturally
available here. What we *can* do, and what this module enables:

  1. Decouple the company catalog from source code (taxonomy/*.json).
  2. Organise companies by professional domain so a domain-classified user
     fans out only to relevant companies — fewer queries, less noise,
     faster scans.
  3. Cache "dead" companies (404 / consistently empty) for 24 hours so we
     don't waste bandwidth on tokens that no longer resolve.

Catalog file format
-------------------
{
  "by_domain": {
    "cybersecurity": { "Company Name": "ats-token", ... },
    "general":       { ... },
    ...
  },
  "user_custom": { "Company Name": "ats-token", ... }
}
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

# In-process negative cache: {(catalog_name, token): expiry_timestamp}
_NEG_CACHE: dict[tuple[str, str], float] = {}
_NEG_TTL_SECONDS = 24 * 3600  # skip dead tokens for 24 hours


def find_taxonomy_dir() -> Path:
    """
    Locate the `taxonomy/` directory regardless of deployment layout.

    Works in:
      - Docker (backend mounted at /app, taxonomy at /app/taxonomy)
      - Host dev (project_root/backend/scrapers/board_catalog.py with
        taxonomy at project_root/taxonomy)
      - Tests run from anywhere with JIA_TAXONOMY_DIR set
    """
    import os
    explicit = os.getenv("JIA_TAXONOMY_DIR")
    if explicit and Path(explicit).is_dir():
        return Path(explicit)

    here = Path(__file__).resolve()
    candidates = [
        here.parent.parent / "taxonomy",          # container: /app/taxonomy
        here.parent.parent.parent / "taxonomy",   # host: project_root/taxonomy
    ]
    for c in candidates:
        if c.is_dir():
            return c
    raise FileNotFoundError(
        f"Cannot locate taxonomy/ directory; tried {[str(c) for c in candidates]}. "
        f"Set JIA_TAXONOMY_DIR to override."
    )


_TAXONOMY_DIR = find_taxonomy_dir()


def load_catalog(filename: str) -> dict:
    """Load a catalog JSON file from /taxonomy. Returns parsed dict."""
    path = _TAXONOMY_DIR / filename
    with open(path) as f:
        return json.load(f)


def select_companies(
    catalog: dict,
    user_domain: Optional[str],
    catalog_name: str,
) -> dict[str, str]:
    """
    Return company → token mapping appropriate for the user's domain.

    If user_domain matches a domain bucket, use that bucket plus user_custom.
    If user_domain is None, "general", or unknown, merge ALL domain buckets
    (so non-domain-classified scans still get full coverage).

    Negative-cached tokens (recent 404s) are excluded.
    """
    by_domain: dict[str, dict[str, str]] = catalog.get("by_domain", {})
    user_custom: dict[str, str] = catalog.get("user_custom", {}) or {}

    selected: dict[str, str] = {}
    if user_domain and user_domain in by_domain and user_domain != "general":
        # Domain-specific scan: bucket for domain + general fallback
        selected.update(by_domain.get("general", {}))
        selected.update(by_domain[user_domain])
    else:
        # No domain or general: merge every bucket
        for bucket in by_domain.values():
            selected.update(bucket)

    selected.update(user_custom)

    # Drop negatively cached tokens
    now = time.time()
    pruned = {
        company: token
        for company, token in selected.items()
        if _NEG_CACHE.get((catalog_name, token), 0) < now
    }
    return pruned


def mark_dead(catalog_name: str, token: str) -> None:
    """Negatively cache a token that returned 404 / empty so we skip it for 24h."""
    _NEG_CACHE[(catalog_name, token)] = time.time() + _NEG_TTL_SECONDS


def clear_negative_cache() -> None:
    """Test/admin helper: drop all negative cache entries."""
    _NEG_CACHE.clear()
