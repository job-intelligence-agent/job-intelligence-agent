"""
Job normalizer — post-scrape cleaning pipeline.

Three responsibilities:
  1. strip_boilerplate()  — remove EEO statements, legal disclaimers, filler
  2. tag_seniority()      — classify junior/mid/senior/staff/principal/executive
  3. extract_salary()     — parse salary ranges from varied text formats

Called by the scraper orchestrator after dedup, before DB insert.
Operates purely on text — no DB or network calls.
"""
import json
import re
from pathlib import Path
from typing import Optional

from scrapers.board_catalog import find_taxonomy_dir as _find_tax_dir
_TAXONOMY_PATH = _find_tax_dir() / "skills.json"
_taxonomy: Optional[dict] = None

# Salary patterns ordered from most-specific to least-specific
_SALARY_PATTERNS = [
    # $120,000 - $180,000 / $120k - $180k
    re.compile(
        r"\$\s*([\d,]+)\s*(?:k|K)?\s*(?:[-–—]|to)\s*\$\s*([\d,]+)\s*(?:k|K)?",
        re.IGNORECASE,
    ),
    # 120,000 - 180,000 USD  (no $ sign)
    re.compile(
        r"\b([\d,]{5,})\s*(?:[-–—]|to)\s*([\d,]{5,})\s*(?:usd|USD|dollars?)",
        re.IGNORECASE,
    ),
    # 120k - 180k  (k suffix, no $)
    re.compile(
        r"\b(\d{2,3})\s*[kK]\s*(?:[-–—]|to)\s*(\d{2,3})\s*[kK]",
        re.IGNORECASE,
    ),
    # Single value: $150,000 or $150k
    re.compile(r"\$\s*([\d,]+)\s*(?:k|K)?(?!\s*[-–—])", re.IGNORECASE),
]

_CURRENCY_HINT = re.compile(r"\b(EUR|GBP|CAD|AUD|INR|SGD)\b", re.IGNORECASE)

# Boilerplate phrases compiled once
_BOILERPLATE_COMPILED: Optional[list[re.Pattern]] = None


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------

def _load_taxonomy() -> dict:
    global _taxonomy
    if _taxonomy is None:
        with open(_TAXONOMY_PATH) as f:
            _taxonomy = json.load(f)
    return _taxonomy


def _get_boilerplate_patterns() -> list[re.Pattern]:
    global _BOILERPLATE_COMPILED
    if _BOILERPLATE_COMPILED is None:
        taxonomy = _load_taxonomy()
        _BOILERPLATE_COMPILED = [
            re.compile(re.escape(phrase), re.IGNORECASE)
            for phrase in taxonomy.get("boilerplate_blacklist", [])
        ]
    return _BOILERPLATE_COMPILED


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def strip_boilerplate(text: str) -> str:
    """Remove EEO statements, legal disclaimers, and filler from description text."""
    for pattern in _get_boilerplate_patterns():
        text = pattern.sub("", text)
    # Collapse excessive whitespace left by removals
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def tag_seniority(title: str, description: str) -> str:
    """
    Return one of: junior, mid, senior, staff, principal, executive.
    Title signals take precedence over description signals.
    Default: 'mid'.
    """
    taxonomy = _load_taxonomy()
    seniority_signals: dict = taxonomy.get("seniority_signals", {})

    title_lower = title.lower()
    desc_lower = description.lower()

    # Title-first pass — strongest signal
    for level, signals in seniority_signals.items():
        if any(s in title_lower for s in signals):
            return level

    # Description fallback
    for level, signals in seniority_signals.items():
        if any(s in desc_lower for s in signals):
            return level

    return "mid"


def extract_salary(text: str) -> dict:
    """
    Parse salary range from text. Returns:
      {"min": float, "max": float, "currency": str}  on success
      {}  if no salary found

    Handles: $120k–$180k, $120,000–$180,000, 120k to 180k, 120000–180000 USD.
    Normalises 'k' suffix → full value. Single-value listings return min==max.
    """
    if not text:
        return {}

    # Detect non-USD currency before parsing numbers
    currency_match = _CURRENCY_HINT.search(text)
    currency = currency_match.group(1).upper() if currency_match else "USD"

    for pattern in _SALARY_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue

        groups = match.groups()
        lo_raw = groups[0].replace(",", "")
        hi_raw = groups[1].replace(",", "") if len(groups) > 1 else lo_raw

        lo = float(lo_raw)
        hi = float(hi_raw)

        # Normalise k-suffix (patterns that captured digits only, e.g. "120" from "120k")
        if lo < 1000:
            lo *= 1000
        if hi < 1000:
            hi *= 1000

        # Sanity: reject implausible values
        if lo > 10_000_000 or hi > 10_000_000 or lo < 0:
            continue
        if hi < lo:
            lo, hi = hi, lo

        return {"min": lo, "max": hi, "currency": currency}

    return {}


def normalise_job(job: dict) -> dict:
    """
    Apply the full normalisation pipeline to a raw job dict.
    Returns the same dict mutated in place (also returned for convenience).

    Mutates:
      - description: boilerplate stripped
      - seniority: tagged from title + description
      - salary_min/salary_max/salary_currency: extracted from salary_raw or description
    """
    description = job.get("description", "") or ""
    title = job.get("title", "") or ""
    salary_raw = job.get("salary_raw", "") or ""

    job["description"] = strip_boilerplate(description)
    job["seniority"] = tag_seniority(title, description)

    salary = extract_salary(salary_raw) or extract_salary(description)
    if salary:
        job["salary_min"] = salary.get("min")
        job["salary_max"] = salary.get("max")
        job["salary_currency"] = salary.get("currency", "USD")
    else:
        job.setdefault("salary_min", None)
        job.setdefault("salary_max", None)
        job.setdefault("salary_currency", None)

    return job
