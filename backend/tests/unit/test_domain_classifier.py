"""
Unit tests for services.domain_classifier.

The classifier's job is to decide whether a job posting belongs to the user's
professional domain. The hardest cases are the "adjacent" roles like
"Trust and Safety Engineer" which is security-adjacent without containing
literal cybersecurity keywords. These tests pin those edge cases in place.
"""
from services.domain_classifier import classify_domain, score_job_for_domain


def test_classify_domain_security_resume():
    skills = [
        "incident response", "siem", "edr", "threat hunting",
        "penetration testing", "burp suite", "wireshark",
    ]
    domain, confidence = classify_domain(skills, "Cyber Security Analyst")
    assert domain == "cybersecurity"
    assert confidence >= 0.8


def test_classify_domain_finance_resume():
    skills = [
        "financial modeling", "valuation", "bloomberg",
        "equity research", "investment banking", "fp&a",
    ]
    domain, confidence = classify_domain(skills, "Investment Analyst")
    assert domain == "finance"
    assert confidence >= 0.5


def test_classify_domain_general_when_thin_signal():
    domain, confidence = classify_domain(["communication", "leadership"], "Manager")
    assert domain == "general"
    assert confidence == 0.0


def test_score_job_full_match_security():
    result = score_job_for_domain(
        job_description="Looking for Security Engineer with SIEM, EDR, incident response, threat hunting experience",
        job_title="Senior Security Engineer",
        user_domain="cybersecurity",
        user_confidence=0.9,
    )
    assert result["matches"] is True
    assert result["is_adjacent"] is False
    assert result["confidence"] >= 0.7


def test_score_job_adjacent_trust_and_safety():
    """The case the user explicitly flagged: T&S Engineer should be adjacent,
    not excluded, for a security professional."""
    result = score_job_for_domain(
        job_description="Build trust and safety systems, fraud detection, content moderation",
        job_title="Trust and Safety Engineer",
        user_domain="cybersecurity",
        user_confidence=0.9,
    )
    assert result["matches"] is True
    assert result["is_adjacent"] is True


def test_score_job_excluded_when_other_domain_dominates():
    result = score_job_for_domain(
        job_description="Equity research analyst, financial modeling, valuation, M&A, GAAP, IFRS",
        job_title="Investment Analyst",
        user_domain="cybersecurity",
        user_confidence=0.9,
    )
    assert result["matches"] is False


def test_score_job_general_user_always_matches():
    """Users with low domain confidence shouldn't have jobs filtered."""
    result = score_job_for_domain(
        job_description="random unrelated content",
        job_title="Some Role",
        user_domain="general",
        user_confidence=0.1,
    )
    assert result["matches"] is True
    assert result["confidence"] == 1.0


def test_devsecops_works_for_both_security_and_devops():
    """Hybrid roles should not be excluded by either related domain."""
    desc = "DevSecOps engineer Kubernetes Terraform CI/CD vulnerability scanning SIEM"
    sec_result = score_job_for_domain(
        desc, "DevSecOps Engineer", "cybersecurity", 0.9,
    )
    devops_result = score_job_for_domain(
        desc, "DevSecOps Engineer", "devops", 0.9,
    )
    # Both should accept; security finds the security signals, devops finds
    # k8s/terraform/ci-cd
    assert sec_result["matches"] is True
    assert devops_result["matches"] is True
