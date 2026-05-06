"""
PII scrubber — runs on raw resume text BEFORE any LLM call, no exceptions.

Strips: full name, email, phone, physical address, LinkedIn/personal URLs.
LLM receives only: job titles, skills, companies, years, education,
certifications, project descriptions.
"""
import re
from dataclasses import dataclass, field
from typing import Optional

# ---------------------------------------------------------------------------
# Compiled patterns
# ---------------------------------------------------------------------------

_EMAIL = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}",
    re.IGNORECASE,
)

_PHONE = re.compile(
    r"""
    (?:
        (?:\+?1[\s\-.]?)?          # optional country code
        (?:\(?\d{3}\)?[\s\-.]?)    # area code
        \d{3}[\s\-.]?\d{4}         # local number
        |
        \+\d{1,3}[\s\-.]?\d{4,14} # international format
    )
    """,
    re.VERBOSE,
)

_URL = re.compile(
    r"(?:https?://|www\.)\S+",
    re.IGNORECASE,
)

_LINKEDIN = re.compile(
    r"(?:https?://)?(?:www\.)?linkedin\.com/\S*",
    re.IGNORECASE,
)

_GITHUB = re.compile(
    r"(?:https?://)?(?:www\.)?github\.com/\S*",
    re.IGNORECASE,
)

# Street address: number + street name + type (St, Ave, Rd, Blvd, Dr, Ln, etc.)
_STREET = re.compile(
    r"\d{1,5}\s+(?:[A-Z][a-z]+\s+){1,3}"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|"
    r"Lane|Ln|Court|Ct|Place|Pl|Way|Terrace|Ter|Circle|Cir)"
    r"\.?(?:\s+(?:Apt|Suite|Ste|Unit|#)\s*[\w\-]+)?",
    re.IGNORECASE,
)

# US ZIP / ZIP+4
_ZIP = re.compile(r"\b\d{5}(?:-\d{4})?\b")

# City, STATE ZIP  (e.g. "Boston, MA 02101")
_CITY_STATE_ZIP = re.compile(
    r"[A-Z][a-zA-Z\s]{2,20},\s*[A-Z]{2}\s*\d{5}(?:-\d{4})?",
)

# ---------------------------------------------------------------------------
# Name detection heuristics (no spaCy dependency at this layer)
# ---------------------------------------------------------------------------
# Resumes almost always have the candidate's name at the very top,
# often alone on the first 1-3 lines and in Title Case.
# We strip those lines if they look like a personal name (2-4 words, Title Case,
# no digits, no common resume section keywords).

_SECTION_KEYWORDS = frozenset([
    "summary", "objective", "experience", "education", "skills",
    "projects", "certifications", "awards", "publications", "references",
    "profile", "professional", "technical", "languages", "interests",
    "achievements", "contact", "information", "work", "career",
])

_NAME_LINE = re.compile(
    r"^([A-Z][a-z'\-]+(?:\s+[A-Z][a-z'\-]+){1,3})$"
)


def _looks_like_name(line: str) -> bool:
    stripped = line.strip()
    if not stripped or any(c.isdigit() for c in stripped):
        return False
    if stripped.lower() in _SECTION_KEYWORDS:
        return False
    m = _NAME_LINE.match(stripped)
    return m is not None


def _scrub_name_from_header(text: str) -> str:
    """
    Scan the first 5 non-empty lines for a name-like line and redact it.
    Only removes the first match to avoid over-redacting company names.
    """
    lines = text.split("\n")
    checked = 0
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        checked += 1
        if checked > 5:
            break
        if _looks_like_name(line):
            lines[i] = "[NAME REDACTED]"
            break
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

@dataclass
class ScrubResult:
    scrubbed_text: str
    redactions: dict = field(default_factory=dict)  # type -> count


def scrub(raw_text: str) -> ScrubResult:
    """
    Strip PII from resume text. Returns scrubbed text and a redaction summary.
    Must be called before any LLM API call — enforced by ResumeSkill.preflight_check.
    """
    text = raw_text
    counts: dict[str, int] = {}

    # 1. Name (header heuristic — runs first so regex below can't partially match it)
    before = text
    text = _scrub_name_from_header(text)
    if text != before:
        counts["name"] = 1

    # 2. LinkedIn (before generic URL so we can use a specific label)
    matches = _LINKEDIN.findall(text)
    if matches:
        counts["linkedin_url"] = len(matches)
        text = _LINKEDIN.sub("[LINKEDIN REDACTED]", text)

    # 3. GitHub (before generic URL)
    matches = _GITHUB.findall(text)
    if matches:
        counts["github_url"] = len(matches)
        text = _GITHUB.sub("[GITHUB REDACTED]", text)

    # 4. Other URLs
    matches = _URL.findall(text)
    if matches:
        counts["url"] = len(matches)
        text = _URL.sub("[URL REDACTED]", text)

    # 5. Email
    matches = _EMAIL.findall(text)
    if matches:
        counts["email"] = len(matches)
        text = _EMAIL.sub("[EMAIL REDACTED]", text)

    # 6. Phone
    matches = _PHONE.findall(text)
    if matches:
        counts["phone"] = len(matches)
        text = _PHONE.sub("[PHONE REDACTED]", text)

    # 7. Street address
    matches = _STREET.findall(text)
    if matches:
        counts["street_address"] = len(matches)
        text = _STREET.sub("[ADDRESS REDACTED]", text)

    # 8. City, STATE ZIP
    matches = _CITY_STATE_ZIP.findall(text)
    if matches:
        counts["city_state_zip"] = len(matches)
        text = _CITY_STATE_ZIP.sub("[LOCATION REDACTED]", text)

    return ScrubResult(scrubbed_text=text, redactions=counts)


def assert_no_pii(text: str) -> Optional[str]:
    """
    Lightweight post-scrub verification. Returns a warning string if
    obvious PII patterns are still detected, None if clean.
    Used by hallucination_guard as a double-check before LLM submission.
    """
    if _EMAIL.search(text):
        return "email address still present after scrubbing"
    if _PHONE.search(text):
        return "phone number still present after scrubbing"
    if _LINKEDIN.search(text):
        return "LinkedIn URL still present after scrubbing"
    return None
