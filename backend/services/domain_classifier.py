"""
Domain classifier — maps a professional profile (skills + title) to a domain label,
and checks whether a job description belongs to that domain.

Used by the orchestrator to filter scraped jobs: a security engineer's profile
should not receive finance or HR jobs even if those share the word "analyst".

Domain labels: "cybersecurity" | "finance" | "software_engineering" |
               "data_science" | "devops" | "data_engineering" | "general"
"""
from __future__ import annotations


# ---------------------------------------------------------------------------
# Signal tables — each domain is characterised by tools, titles, and concepts
# that appear in resumes and job descriptions for that domain.
# Longer / more specific phrases first to get more precise hits.
# ---------------------------------------------------------------------------

_DOMAIN_SIGNALS: dict[str, list[str]] = {
    "cybersecurity": [
        # Unambiguous single-word signals (appear in sec JDs, rarely in others)
        "cybersecurity", "infosec", "appsec", "devsecops",
        "siem", "xdr", "edr", "soc",
        "malware", "ransomware", "phishing", "exploit", "vulnerability",
        "forensics", "dfir", "pentest", "pentesting", "firewall",
        "cryptography", "encryption", "authentication", "zero-trust",
        # Multi-word phrases
        "cyber security", "information security", "application security",
        "penetration testing", "red team", "blue team", "threat intelligence",
        "incident response", "digital forensics", "malware analysis",
        "reverse engineering", "vulnerability assessment", "bug bounty",
        "threat hunting", "security operations", "soc analyst",
        "threat detection", "vulnerability management", "security monitoring",
        # Tools / platforms
        "splunk", "wireshark", "metasploit", "burp suite", "nessus", "qualys",
        "crowdstrike", "sentinelone", "microsoft defender", "palo alto",
        "checkpoint", "fortinet", "snort", "zeek", "kali linux",
        "nmap", "nikto", "owasp", "mitre att&ck",
        # Certs / standards
        "oscp", "ceh", "cissp", "cism", "security+", "gpen", "gcih", "gcfa",
        "nist", "iso 27001", "soc 2", "gdpr compliance", "pci dss",
        # Roles
        "security analyst", "security engineer", "security architect",
        "penetration tester", "threat analyst", "malware researcher",
    ],
    "finance": [
        # Concepts
        "financial analysis", "financial modeling", "valuation", "investment",
        "portfolio management", "asset management", "equity research",
        "fixed income", "derivatives", "m&a", "mergers and acquisitions",
        "private equity", "hedge fund", "venture capital", "investment banking",
        "risk management", "credit risk", "market risk", "quantitative finance",
        "algorithmic trading", "treasury management", "budget forecasting",
        "financial planning", "fp&a", "cost accounting",
        # Tools / platforms
        "bloomberg", "factset", "capital iq", "refinitiv", "morningstar",
        "excel financial", "vba", "sql reporting", "power bi", "tableau finance",
        # Certs / standards
        "cfa", "frm", "cpa", "cma", "cfp", "caia", "series 7", "series 63",
        "gaap", "ifrs", "sox compliance",
        # Roles
        "financial analyst", "investment analyst", "portfolio analyst",
        "quantitative analyst", "risk analyst", "credit analyst",
        "wealth management", "financial advisor",
    ],
    "software_engineering": [
        # Languages
        "python", "java", "javascript", "typescript", "golang", "go lang",
        "rust", "c++", "c#", "kotlin", "swift", "scala", "ruby", "php",
        # Frameworks / platforms
        "react", "vue", "angular", "node.js", "django", "fastapi", "flask",
        "spring boot", "rails", "graphql", "rest api", "grpc",
        "microservices", "distributed systems", "system design",
        # Concepts
        "software engineering", "backend development", "frontend development",
        "full stack", "object-oriented", "test-driven development", "tdd",
        "agile", "scrum", "code review", "algorithms", "data structures",
        # Tools
        "git", "github", "jira", "ci/cd pipeline",
        # Roles
        "software engineer", "software developer", "backend engineer",
        "frontend engineer", "full stack engineer", "mobile engineer",
    ],
    "data_science": [
        # Concepts
        "machine learning", "deep learning", "neural network", "nlp",
        "natural language processing", "computer vision", "reinforcement learning",
        "statistical modeling", "predictive modeling", "feature engineering",
        "model training", "model deployment", "mlops", "llm", "generative ai",
        "a/b testing", "experimentation", "causal inference",
        # Tools / frameworks
        "tensorflow", "pytorch", "scikit-learn", "xgboost", "lightgbm",
        "pandas", "numpy", "scipy", "matplotlib", "seaborn",
        "hugging face", "langchain", "openai api",
        "jupyter", "databricks", "sagemaker", "vertex ai",
        # Languages (data-science context)
        "python data", "r statistical", "spark ml", "hadoop",
        # Roles
        "data scientist", "ml engineer", "machine learning engineer",
        "ai researcher", "research scientist", "applied scientist",
    ],
    "devops": [
        # Concepts
        "devops", "site reliability", "sre", "platform engineering",
        "infrastructure as code", "iac", "ci/cd", "continuous integration",
        "continuous deployment", "gitops", "observability", "monitoring",
        "incident management", "on-call",
        # Tools
        "kubernetes", "helm", "docker", "containerd",
        "terraform", "pulumi", "ansible", "puppet", "chef",
        "jenkins", "github actions", "gitlab ci", "argocd", "flux",
        "prometheus", "grafana", "datadog", "new relic", "pagerduty",
        "elk stack", "opensearch", "loki",
        # Cloud
        "aws", "gcp", "azure", "cloud infrastructure",
        # Roles
        "devops engineer", "platform engineer", "infrastructure engineer",
        "cloud engineer", "reliability engineer",
    ],
    "data_engineering": [
        # Concepts
        "data engineering", "data pipeline", "etl", "elt", "data warehouse",
        "data lake", "data lakehouse", "batch processing", "stream processing",
        "data governance", "data quality", "data lineage", "data catalog",
        # Tools
        "apache spark", "apache kafka", "apache airflow", "apache flink",
        "dbt", "fivetran", "stitch", "airbyte",
        "snowflake", "bigquery", "redshift", "databricks", "delta lake",
        "postgresql", "mysql", "cassandra", "mongodb", "redis",
        "hadoop", "hive", "presto", "trino",
        # Roles
        "data engineer", "analytics engineer", "etl developer",
        "database engineer", "warehouse engineer",
    ],
}

# Related domains — if user is in domain A, also allow jobs from domains B
# (prevents over-filtering for hybrid roles)
_RELATED_DOMAINS: dict[str, set[str]] = {
    "cybersecurity": {"devops"},          # devsecops overlaps
    "devops":        {"software_engineering", "data_engineering"},
    "data_science":  {"software_engineering", "data_engineering"},
    "data_engineering": {"software_engineering", "data_science"},
    "software_engineering": {"devops", "data_engineering"},
    "finance":       set(),               # finance is its own silo
}


# Adjacent-role keywords — phrases that indicate domain-bordering work even
# when no canonical signals appear. A "Trust and Safety Engineer" is
# security-adjacent; "Risk Engineering" maps to finance + cybersecurity, etc.
# These contribute mid-confidence (0.55) when present, so the role is
# included with an "Adjacent role" badge instead of dropped.
_ADJACENT_DOMAINS: dict[str, list[str]] = {
    "cybersecurity": [
        "trust and safety", "fraud detection", "fraud prevention",
        "identity verification", "platform integrity", "abuse prevention",
        "content moderation", "risk engineering", "product security",
        "appsec engineer", "site reliability", "platform safety",
    ],
    "software_engineering": [
        "platform engineering", "developer experience",
        "developer productivity", "tooling engineer", "internal tools",
    ],
    "data_science": [
        "applied research", "research engineer", "decision science",
    ],
    "devops": [
        "infrastructure engineer", "build engineer",
        "developer infrastructure",
    ],
    "data_engineering": [
        "analytics engineer", "bi engineer", "reporting engineer",
    ],
    "finance": [
        "fintech", "banking technology", "trading platform",
    ],
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def classify_domain(skills: list[str], title: str = "") -> tuple[str, float]:
    """
    Return (primary_domain, confidence) from a user's resume profile.

    confidence is 0.0–1.0; below 0.3 we treat it as "general" (no restriction).
    """
    probe = " ".join(skills + [title]).lower()
    scores: dict[str, int] = {}

    for domain, signals in _DOMAIN_SIGNALS.items():
        scores[domain] = sum(1 for sig in signals if sig in probe)

    if not any(scores.values()):
        return "general", 0.0

    primary = max(scores, key=lambda d: scores[d])
    # Confidence saturates at 5 signal hits → 1.0
    confidence = min(1.0, scores[primary] / 5.0)
    return primary, confidence


def score_job_for_domain(
    job_description: str,
    job_title: str,
    user_domain: str,
    user_confidence: float,
) -> dict:
    """
    Confidence-scored domain-fit analysis. Returns:
        {
            "matches": bool,     # include in main results?
            "confidence": float, # 0.0–1.0
            "is_adjacent": bool, # show "Adjacent role" badge?
            "reason": str,       # human-readable explanation
        }

    Confidence buckets and their effect:
        >= 0.70  → matches=True,  is_adjacent=False  (full match)
        0.45-0.69→ matches=True,  is_adjacent=True   (adjacent — badged)
        < 0.45   → matches=False, is_adjacent=False  (excluded)

    A user_domain of "general" or low user_confidence (<0.3) bypasses scoring
    entirely — every job matches with confidence 1.0.
    """
    if user_domain == "general" or user_confidence < 0.3:
        return {
            "matches": True,
            "confidence": 1.0,
            "is_adjacent": False,
            "reason": "no domain filter (user profile too general)",
        }

    title_lower = (job_title or "").lower()
    desc_lower = (job_description or "").lower()
    combined = title_lower + " " + desc_lower

    own_signals = _DOMAIN_SIGNALS.get(user_domain, [])
    related_domains = _RELATED_DOMAINS.get(user_domain, set())
    adjacent_phrases = _ADJACENT_DOMAINS.get(user_domain, [])

    # Title is the strongest signal — exact keyword in title => high confidence
    title_hit = any(sig in title_lower for sig in own_signals)
    desc_hits = sum(1 for sig in own_signals if sig in desc_lower)
    adjacent_hit = any(phrase in combined for phrase in adjacent_phrases)

    related_hits = max(
        (sum(1 for sig in _DOMAIN_SIGNALS.get(r, []) if sig in combined)
         for r in related_domains),
        default=0,
    )

    # Compute confidence
    if title_hit:
        confidence = 0.95
        reason = "domain keyword in job title"
    elif desc_hits >= 3:
        confidence = 0.80
        reason = f"{desc_hits} domain signals in description"
    elif desc_hits >= 1 and related_hits >= 2:
        confidence = 0.75
        reason = "weak domain signal + strong related-domain signals (hybrid role)"
    elif adjacent_hit and desc_hits >= 1:
        confidence = 0.65
        reason = "adjacent-role keyword + light domain signal"
    elif adjacent_hit:
        confidence = 0.55
        reason = "adjacent-role keyword"
    elif related_hits >= 3:
        confidence = 0.55
        reason = "related-domain signals only (likely hybrid)"
    elif desc_hits >= 1:
        confidence = 0.50
        reason = "single domain signal in description"
    else:
        confidence = 0.0
        reason = "no domain signals found"

    # Penalty: another (unrelated) domain dominates
    for other_domain, signals in _DOMAIN_SIGNALS.items():
        if other_domain == user_domain or other_domain in related_domains:
            continue
        other_hits = sum(1 for sig in signals if sig in combined)
        if other_hits >= 3 and desc_hits < 2 and related_hits < 2:
            confidence = min(confidence, 0.30)
            reason = f"strong {other_domain} signals dominate"
            break

    matches = confidence >= 0.45
    is_adjacent = matches and confidence < 0.70
    return {
        "matches": matches,
        "confidence": round(confidence, 2),
        "is_adjacent": is_adjacent,
        "reason": reason,
    }


def job_matches_domain(
    job_description: str,
    job_title: str,
    user_domain: str,
    confidence: float,
    threshold: int = 2,
) -> bool:
    """
    Return True if a job belongs to the user's professional domain.

    Rules:
    - If user domain is "general" or confidence < 0.3: always True (no filter)
    - If job title is in a DIFFERENT domain's signal list with 3+ hits: False
    - If job description has `threshold` hits for user's domain signals: True
    - Also allow related/adjacent domains (e.g. devops for a cybersecurity person)
    """
    if user_domain == "general" or confidence < 0.3:
        return True

    desc_lower = (job_description or "").lower()
    title_lower = (job_title or "").lower()
    combined = desc_lower + " " + title_lower

    # Strong signal in a completely DIFFERENT domain → reject.
    # Threshold = 3: if 3+ unambiguous signals from another domain appear
    # and fewer than `threshold` from the user's own domain, it's a mismatch.
    # Exception: if a RELATED domain is also strongly represented, it's a
    # hybrid role (e.g. DevSecOps) — allow it through.
    own_signals = _DOMAIN_SIGNALS.get(user_domain, [])
    related_domains = _RELATED_DOMAINS.get(user_domain, set())
    own_hits = sum(1 for sig in own_signals if sig in combined)
    related_hits_max = max(
        (sum(1 for sig in _DOMAIN_SIGNALS.get(r, []) if sig in combined)
         for r in related_domains),
        default=0,
    )
    for other_domain, signals in _DOMAIN_SIGNALS.items():
        if other_domain == user_domain:
            continue
        if other_domain in related_domains:
            continue
        other_hits = sum(1 for sig in signals if sig in combined)
        # Allow through if a related domain is bridging (hybrid role)
        if other_hits >= 3 and own_hits < threshold and related_hits_max < 2:
            return False

    # Check user's own domain signals (re-use already-computed own_hits)
    if own_hits >= threshold:
        return True

    # Check related domains
    for related in _RELATED_DOMAINS.get(user_domain, set()):
        related_hits = sum(
            1 for sig in _DOMAIN_SIGNALS.get(related, []) if sig in combined
        )
        if related_hits >= threshold:
            return True

    # No domain signals at all — pass through (could be a generic listing)
    # Only reject if another domain clearly claimed the job above
    return True
