"""
Unit tests for scrapers.role_normalizer.

Compound terms must be collapsed before tokenisation so "cyber security"
becomes "cybersecurity" and matches the same skill as "cybersecurity"
written as a single word.
"""
from scrapers.role_normalizer import normalize, tokenize_role


def test_cyber_security_compounds():
    assert "cybersecurity" in normalize("cyber security analyst")
    assert "cyber security" not in normalize("cyber security analyst")


def test_machine_learning_compounds():
    out = normalize("Senior Machine Learning Engineer")
    assert "machinelearning" in out
    assert "machine learning" not in out


def test_penetration_testing_compounds():
    out = normalize("Penetration Tester")
    assert "pentester" in out


def test_normalize_preserves_unrelated_words():
    out = normalize("data engineer with python")
    # "data engineer" is normalized to "dataengineer"; python stays as-is
    assert "python" in out


def test_tokenize_drops_short_and_stop_words():
    tokens = tokenize_role("the senior cyber security engineer for the team")
    assert "the" not in tokens
    assert "for" not in tokens
    assert "cybersecurity" in tokens
    assert "senior" in tokens


def test_tokenize_handles_empty():
    assert tokenize_role("") == []
    assert tokenize_role("a") == []  # too short


def test_normalize_lowercases():
    assert normalize("CYBER SECURITY") == "cybersecurity"
