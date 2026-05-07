"""
Block detector — inspects every HTTP response before parsing begins.
Detects: status codes, body size anomalies, CAPTCHA signatures,
Cloudflare challenges, and honeypot link patterns.

On block detection: caller must apply exponential backoff, rotate fingerprint,
and log the event. Never hammer a blocked source.
"""
import re
from dataclasses import dataclass
from typing import Optional


# ---------------------------------------------------------------------------
# Detection signatures
# ---------------------------------------------------------------------------

_CAPTCHA_SIGNATURES = [
    "hcaptcha.com",
    "recaptcha",
    "g-recaptcha",
    "cf-challenge",
    "cf_chl_opt",
    "just a moment",
    "checking your browser",
    "ddos-guard",
    "please verify you are a human",
    "enable javascript and cookies",
    # Cloudflare challenge-specific — NOT "cloudflare" alone (too broad,
    # triggers on job boards that run on Cloudflare infrastructure)
    "cf-browser-verification",
    "challenge-platform",
]

_HONEYPOT_PATTERNS = [
    re.compile(r'display\s*:\s*none.*?href', re.IGNORECASE | re.DOTALL),
    re.compile(r'visibility\s*:\s*hidden.*?href', re.IGNORECASE | re.DOTALL),
    re.compile(r'<a[^>]+class="[^"]*trap[^"]*"', re.IGNORECASE),
    re.compile(r'<a[^>]+id="[^"]*honeypot[^"]*"', re.IGNORECASE),
    re.compile(r'<input[^>]+name="[^"]*honeypot[^"]*"', re.IGNORECASE),
    re.compile(r'<input[^>]+id="[^"]*trap[^"]*"', re.IGNORECASE),
]

# Minimum body size for a real page — block pages are typically tiny
_MIN_REAL_BODY_BYTES = 500

# Status codes that always indicate a block
_BLOCK_STATUS_CODES = {403, 429, 503}

# Status codes that may indicate a block (check body too)
_SUSPICIOUS_STATUS_CODES = {200, 202}


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class BlockResult:
    blocked: bool
    reason: Optional[str] = None
    honeypot: bool = False
    captcha: bool = False
    status_code: Optional[int] = None
    retry_after_seconds: Optional[int] = None

    @classmethod
    def clean(cls) -> "BlockResult":
        return cls(blocked=False)

    @classmethod
    def block(cls, reason: str, **kwargs) -> "BlockResult":
        return cls(blocked=True, reason=reason, **kwargs)


# ---------------------------------------------------------------------------
# Detection functions
# ---------------------------------------------------------------------------

def inspect(
    status_code: int,
    body: str,
    headers: Optional[dict] = None,
    api_call: bool = False,
) -> BlockResult:
    """
    Full block inspection. Call on every response before parsing.

    Args:
        status_code: HTTP status code
        body:        response body text
        headers:     response headers dict (optional, improves detection)
        api_call:    skip body-size check for JSON API responses (small but valid)
    """
    headers = headers or {}

    # 1. Hard block status codes
    if status_code in _BLOCK_STATUS_CODES:
        retry_after = _parse_retry_after(headers)
        reason = f"HTTP {status_code}"
        if status_code == 429:
            reason = f"Rate limited (HTTP 429)"
        elif status_code == 403:
            reason = "Access forbidden (HTTP 403)"
        elif status_code == 503:
            reason = "Service unavailable (HTTP 503)"
        return BlockResult.block(
            reason=reason,
            status_code=status_code,
            retry_after_seconds=retry_after,
        )

    # 2. Body too small — almost certainly a block/redirect page.
    # Skip for API calls: JSON APIs legitimately return tiny bodies (e.g. "[]").
    if not api_call and len(body) < _MIN_REAL_BODY_BYTES:
        return BlockResult.block(
            reason=f"Response body too small ({len(body)} bytes) — likely a block page",
            status_code=status_code,
        )

    body_lower = body.lower()

    # 3. CAPTCHA signatures
    for sig in _CAPTCHA_SIGNATURES:
        if sig in body_lower:
            return BlockResult.block(
                reason=f"CAPTCHA/challenge detected: '{sig}'",
                captcha=True,
                status_code=status_code,
            )

    # 4. Honeypot links in page HTML.
    # Skip this check for JSON API responses. ATS APIs (Greenhouse, Lever,
    # LinkedIn guest API) return job descriptions as embedded HTML strings —
    # cybersecurity job posts that legitimately mention "honeypot" deployment
    # match our regex even though the response is benign JSON.
    # Honeypot defenses target HTML page crawlers, not JSON consumers.
    if not api_call:
        for pattern in _HONEYPOT_PATTERNS:
            if pattern.search(body):
                return BlockResult.block(
                    reason="Honeypot link pattern detected in page HTML",
                    honeypot=True,
                    status_code=status_code,
                )

    return BlockResult.clean()


def inspect_url(url: str) -> Optional[str]:
    """
    Check if a URL looks like a honeypot before following it.
    Returns warning string if suspicious, None if safe.
    """
    url_lower = url.lower()
    suspicious_terms = ["trap", "honeypot", "bot-check", "canary", "decoy"]
    for term in suspicious_terms:
        if term in url_lower:
            return f"Suspicious URL term '{term}' in: {url}"
    return None


def backoff_seconds(retry_count: int, base: int = 2, max_wait: int = 32) -> float:
    """Exponential backoff: base^retry_count, capped at max_wait seconds."""
    return min(base ** retry_count, max_wait)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_retry_after(headers: dict) -> Optional[int]:
    """Parse Retry-After header if present."""
    value = headers.get("Retry-After") or headers.get("retry-after")
    if value:
        try:
            return int(value)
        except (ValueError, TypeError):
            pass
    return None
