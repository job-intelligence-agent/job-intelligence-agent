import re


_EMAIL = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
_PHONE = re.compile(r"(\+?\d[\d\s\-().]{7,}\d)")
_URL = re.compile(r"https?://\S+|www\.\S+|linkedin\.com/\S+")


def scrub(text: str) -> str:
    """Strip PII from resume text before any LLM call."""
    text = _EMAIL.sub("[EMAIL REDACTED]", text)
    text = _PHONE.sub("[PHONE REDACTED]", text)
    text = _URL.sub("[URL REDACTED]", text)
    return text
