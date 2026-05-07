"""
Unit tests for the double-scoring combiners in displacement_agent.

These ensure that when the LLM is called twice (or three times for high
divergence), the final score is constructed correctly: average for
high/medium confidence, median for the 3-call low-confidence path.
"""
from agents.displacement_agent import _average_scores, _median_scores


def test_average_two_scores():
    a = {
        "irreplaceability_score": 80, "ai_risk_score": 30,
        "half_life_months": 60, "ai_tasks_pct": 25,
        "trajectory": "stable", "bridge_recommendation": "A",
    }
    b = {
        "irreplaceability_score": 70, "ai_risk_score": 40,
        "half_life_months": 50, "ai_tasks_pct": 35,
        "trajectory": "stable", "bridge_recommendation": "B",
    }
    avg = _average_scores(a, b)
    assert avg["irreplaceability_score"] == 75
    assert avg["ai_risk_score"] == 35
    assert avg["half_life_months"] == 55
    assert avg["ai_tasks_pct"] == 30


def test_average_handles_missing_field():
    """When one side is missing a numeric field, the other is preserved."""
    a = {"irreplaceability_score": 80, "ai_risk_score": 30, "trajectory": "stable"}
    b = {"irreplaceability_score": 70, "trajectory": "stable"}  # missing ai_risk_score
    avg = _average_scores(a, b)
    # ai_risk_score from a should be preserved (the .update(a) base copy)
    assert avg["ai_risk_score"] == 30
    assert avg["irreplaceability_score"] == 75


def test_median_three_scores():
    a = {"irreplaceability_score": 80, "ai_risk_score": 30, "half_life_months": 60}
    b = {"irreplaceability_score": 70, "ai_risk_score": 40, "half_life_months": 50}
    c = {"irreplaceability_score": 60, "ai_risk_score": 50, "half_life_months": 40}
    med = _median_scores(a, b, c)
    assert med["irreplaceability_score"] == 70
    assert med["ai_risk_score"] == 40
    assert med["half_life_months"] == 50


def test_median_handles_outlier():
    """If the LLM's third call is wildly different, median still picks the middle."""
    a = {"ai_risk_score": 30}
    b = {"ai_risk_score": 35}
    c = {"ai_risk_score": 95}  # outlier
    med = _median_scores(a, b, c)
    assert med["ai_risk_score"] == 35  # middle value, not influenced by 95


def test_average_carries_over_text_fields():
    """trajectory and bridge_recommendation aren't averaged; first non-empty wins."""
    a = {"irreplaceability_score": 80, "ai_risk_score": 30}  # no text fields
    b = {
        "irreplaceability_score": 70, "ai_risk_score": 40,
        "trajectory": "declining", "bridge_recommendation": "from b",
    }
    avg = _average_scores(a, b)
    # b's text fields are used since a has none
    assert avg["trajectory"] == "declining"
    assert avg["bridge_recommendation"] == "from b"
