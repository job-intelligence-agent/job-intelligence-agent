import json
import re
from pathlib import Path

_TAXONOMY_PATH = Path(__file__).parent.parent / "taxonomy" / "skills.json"
_taxonomy = None


def _load_taxonomy() -> dict:
    global _taxonomy
    if _taxonomy is None:
        with open(_TAXONOMY_PATH) as f:
            _taxonomy = json.load(f)
    return _taxonomy


def strip_boilerplate(text: str) -> str:
    taxonomy = _load_taxonomy()
    for phrase in taxonomy.get("boilerplate_blacklist", []):
        text = re.sub(re.escape(phrase), "", text, flags=re.IGNORECASE)
    return text


def tag_seniority(title: str, description: str) -> str:
    taxonomy = _load_taxonomy()
    combined = f"{title} {description}".lower()
    for level, signals in taxonomy.get("seniority_signals", {}).items():
        if any(s in combined for s in signals):
            return level
    return "mid"


def extract_salary(text: str) -> dict:
    pattern = re.compile(r"\$?([\d,]+)\s*(?:k|K)?\s*[-–]\s*\$?([\d,]+)\s*(?:k|K)?")
    match = pattern.search(text)
    if match:
        lo = float(match.group(1).replace(",", ""))
        hi = float(match.group(2).replace(",", ""))
        if lo < 1000:
            lo *= 1000
        if hi < 1000:
            hi *= 1000
        return {"min": lo, "max": hi, "currency": "USD"}
    return {}
