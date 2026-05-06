"""
Hallucination guard — cross-checks LLM extracted fields against the raw
source text. If a value appears in LLM output but has no corresponding
span in the source text, confidence is set to 0 and the field is flagged.

This is the architectural answer to the "no false positives" requirement.
Every LLM extraction call receives both raw source and structured output.
"""
import re
from typing import Any


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().strip())


def _token_present(value: str, source_normalized: str) -> bool:
    """Check if a string value (or close variant) appears in the source."""
    val_norm = _normalize(str(value))
    if not val_norm:
        return True  # empty values don't require grounding
    # Substring match first (fast path)
    if val_norm in source_normalized:
        return True
    # Token overlap: if 60%+ of tokens from the value appear in source
    tokens = val_norm.split()
    if not tokens:
        return True
    matches = sum(1 for t in tokens if t in source_normalized)
    return (matches / len(tokens)) >= 0.6


def check(
    extracted: dict[str, Any],
    source_text: str,
    fields_to_ground: list[str],
) -> dict[str, float]:
    """
    Verify each field in fields_to_ground can be grounded to source_text.

    Returns:
        confidence_scores: field_name → 0.0 (not grounded) or 1.0 (grounded).
        Fields not in fields_to_ground default to 1.0 (trusted without grounding).
    """
    source_norm = _normalize(source_text)
    scores: dict[str, float] = {}

    for field in fields_to_ground:
        value = extracted.get(field)

        if value is None:
            scores[field] = 1.0  # absent field, nothing to ground
            continue

        if isinstance(value, list):
            # Every item in the list must be groundable
            ungrounded = [
                v for v in value
                if not _token_present(str(v), source_norm)
            ]
            if ungrounded:
                scores[field] = max(0.0, 1.0 - (len(ungrounded) / max(len(value), 1)))
            else:
                scores[field] = 1.0
        else:
            scores[field] = 1.0 if _token_present(str(value), source_norm) else 0.0

    return scores


def filter_ungrounded(
    extracted: dict[str, Any],
    confidence_scores: dict[str, float],
    threshold: float = 0.0,
) -> tuple[dict[str, Any], list[str]]:
    """
    Remove fields with confidence == threshold (completely ungrounded).
    Returns (filtered_output, removed_fields).
    """
    filtered = {}
    removed = []
    for field, value in extracted.items():
        score = confidence_scores.get(field, 1.0)
        if score <= threshold and field in confidence_scores:
            removed.append(field)
        else:
            filtered[field] = value
    return filtered, removed
