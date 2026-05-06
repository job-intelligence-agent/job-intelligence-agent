"""
Confidence validator — flags output fields that fall below their minimum
confidence threshold. Low-confidence fields are marked uncertain rather
than silently passed as facts. The UI surfaces these flags to the user.
"""
from typing import Any


UNCERTAIN_MARKER = "__uncertain__"


def validate(
    output: dict,
    thresholds: dict[str, float],
    confidence_scores: dict[str, float],
) -> tuple[dict, list[str]]:
    """
    Args:
        output:            The structured LLM output dict.
        thresholds:        field_name → minimum confidence (from skill definition).
        confidence_scores: field_name → actual confidence from LLM (0.0–1.0).
                           If a field has no score, it defaults to 1.0 (trusted).

    Returns:
        (flagged_output, low_confidence_fields)
        flagged_output: copy of output with low-confidence fields marked.
        low_confidence_fields: list of field names that were flagged.
    """
    flagged = dict(output)
    low_confidence = []

    for field, min_conf in thresholds.items():
        if field not in output:
            continue
        actual_conf = confidence_scores.get(field, 1.0)
        if actual_conf < min_conf:
            low_confidence.append(field)
            flagged[f"{field}{UNCERTAIN_MARKER}"] = True
            flagged[f"{field}_confidence"] = round(actual_conf, 3)

    return flagged, low_confidence


def extract_confidence_from_llm_output(raw_output: dict) -> dict[str, float]:
    """
    If the LLM was prompted to return confidence scores alongside values,
    extract them. Expects fields named like: {"skill": "python", "skill_confidence": 0.9}
    Returns: {"skill": 0.9}
    """
    scores = {}
    for key, val in raw_output.items():
        if key.endswith("_confidence") and isinstance(val, (int, float)):
            field = key[: -len("_confidence")]
            scores[field] = float(val)
    return scores
