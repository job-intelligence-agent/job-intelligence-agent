"""
Role string normalizer — collapses compound terms before tokenization.

"cyber security analyst" → "cybersecurity analyst"
"pen test engineer"      → "pentest engineer"
"machine learning"       → kept as phrase (bigram-matched downstream)

This ensures that split-word equivalents ("cyber security" / "cybersecurity")
are treated as the same concept when building role tokens.
"""
import re

# Order matters: longer phrases before shorter to avoid partial replacements.
_COMPOUND_MAP: list[tuple[str, str]] = [
    # Security compound terms
    ("cyber security",          "cybersecurity"),
    ("information security",    "infosec"),
    ("application security",    "appsec"),
    ("penetration testing",     "pentesting"),
    ("penetration tester",      "pentester"),
    ("pen testing",             "pentesting"),
    ("pen tester",              "pentester"),
    ("pen test",                "pentest"),
    ("red teaming",             "redteam"),
    ("red team",                "redteam"),
    ("blue team",               "blueteam"),
    ("threat hunting",          "threathunting"),
    ("threat intelligence",     "threatintelligence"),
    ("incident response",       "incidentresponse"),
    ("reverse engineering",     "reverseengineering"),
    ("security operations",     "securityoperations"),
    ("bug bounty",              "bugbounty"),
    # Engineering / tech
    ("machine learning",        "machinelearning"),
    ("deep learning",           "deeplearning"),
    ("natural language",        "naturallanguage"),
    ("computer vision",         "computervision"),
    ("data science",            "datascience"),
    ("data scientist",          "datascientist"),
    ("data engineer",           "dataengineer"),
    ("data engineering",        "dataengineering"),
    ("data analyst",            "dataanalyst"),
    ("site reliability",        "sre"),
    ("cloud computing",         "cloudcomputing"),
    ("full stack",              "fullstack"),
    ("full-stack",              "fullstack"),
    ("back end",                "backend"),
    ("back-end",                "backend"),
    ("front end",               "frontend"),
    ("front-end",               "frontend"),
    ("software engineer",       "softwareengineer"),
    ("software developer",      "softwaredeveloper"),
    # Finance compound terms
    ("financial analyst",       "financialanalyst"),
    ("financial planning",      "financialplanning"),
    ("investment banking",      "investmentbanking"),
    ("risk management",         "riskmanagement"),
    ("asset management",        "assetmanagement"),
    ("private equity",          "privateequity"),
    ("hedge fund",              "hedgefund"),
    ("quantitative analyst",    "quantanalyst"),
    ("business analyst",        "businessanalyst"),
    ("business development",    "businessdevelopment"),
    ("business intelligence",   "businessintelligence"),
    # Operations / HR
    ("project manager",         "projectmanager"),
    ("product manager",         "productmanager"),
    ("product management",      "productmanagement"),
    ("human resources",         "humanresources"),
    ("talent acquisition",      "talentacquisition"),
    ("account manager",         "accountmanager"),
    ("account executive",       "accountexecutive"),
]


def normalize(role: str) -> str:
    """
    Normalize a role string by collapsing known compound terms.
    Input and output are lowercase strings.
    """
    text = role.lower().strip()
    for phrase, replacement in _COMPOUND_MAP:
        # Whole-phrase replacement (word boundaries)
        text = re.sub(
            r'(?<!\w)' + re.escape(phrase) + r'(?!\w)',
            replacement,
            text,
        )
    return text


def tokenize_role(role: str) -> list[str]:
    """
    Normalize then tokenize a role string into meaningful tokens.
    Returns list of lowercase tokens with length > 2, excluding stop words.
    """
    _STOP = frozenset(["and", "the", "for", "with", "from", "into", "that", "this"])
    normalized = normalize(role)
    return [
        t for t in normalized.split()
        if len(t) > 2 and t not in _STOP
    ]
