"""
Abstract base scraper — every scraper implements this interface.
Provides: stealth-layer wiring, block detection, retry logic,
structured logging, and the normalised job dict contract.
"""
import asyncio
import gzip
import re
import zlib
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional

import httpx

from scrapers.stealth.block_detector import inspect as detect_block, backoff_seconds
from scrapers.stealth.fingerprint_rotator import next_fingerprint, Fingerprint
from scrapers.stealth.header_forge import forge, forge_api
from scrapers.stealth.human_pacing import pre_request, honor_retry_after
from scrapers.stealth.request_pacer import pace
from services.logger import get_logger

MAX_RETRIES = 5


class BaseScraper(ABC):
    source_name: str = ""

    def __init__(self):
        if not self.source_name:
            raise RuntimeError(f"{self.__class__.__name__} must set source_name")
        self.logger = get_logger(f"scraper.{self.source_name}")
        self._fingerprint: Optional[Fingerprint] = None
        self._jobs_fetched: int = 0

    # ------------------------------------------------------------------
    # Abstract interface
    # ------------------------------------------------------------------

    @abstractmethod
    async def fetch(self, role: str, limit: int) -> list[dict]:
        """
        Fetch up to `limit` jobs matching `role`.
        Returns list of normalised job dicts (see _normalise_job).
        """

    # ------------------------------------------------------------------
    # HTTP helpers — used by all concrete scrapers
    # ------------------------------------------------------------------

    def _rotate_fingerprint(self) -> Fingerprint:
        self._fingerprint = next_fingerprint()
        self.logger.debug(
            "fingerprint_rotated",
            source=self.source_name,
            fp_id=self._fingerprint.fingerprint_id,
        )
        return self._fingerprint

    async def _get(
        self,
        url: str,
        params: Optional[dict] = None,
        api_call: bool = False,
        origin: Optional[str] = None,
        timeout: float = 30.0,
        extra_headers: Optional[dict] = None,
    ) -> tuple[int, str, dict]:
        """
        Make a GET request with stealth headers and block detection.
        Returns (status_code, body_text, response_headers).
        Raises RuntimeError on max retries exceeded.
        """
        if self._fingerprint is None:
            self._rotate_fingerprint()

        # Honor robots.txt + per-domain budget + jitter BEFORE the first
        # attempt. Subsequent retries skip robots (we already passed it
        # once) but re-apply budget + jitter to avoid hammering during
        # backoff loops.
        allowed = await pre_request(
            url,
            jitter_min=100 if api_call else 300,
            jitter_max=600 if api_call else 1800,
        )
        if not allowed:
            self.logger.info("robots_skip", source=self.source_name, url=url)
            return 0, "", {}

        for attempt in range(1, MAX_RETRIES + 1):
            fp = self._fingerprint

            if api_call and origin:
                headers = forge_api(fp, origin)
            else:
                headers = forge(fp)
            if extra_headers:
                headers = {**headers, **extra_headers}

            try:
                async with httpx.AsyncClient(
                    timeout=timeout,
                    follow_redirects=True,
                ) as client:
                    resp = await client.get(url, headers=headers, params=params)

                # Honor explicit Retry-After on 429/503 — the most direct
                # signal a target gives us about how to back off politely.
                if resp.status_code in (429, 503):
                    waited = await honor_retry_after(resp)
                    if waited and attempt < MAX_RETRIES:
                        self._rotate_fingerprint()
                        continue

                body = _decode_body(resp)
                result = detect_block(resp.status_code, body, dict(resp.headers), api_call=api_call)

                if result.blocked:
                    wait = result.retry_after_seconds or backoff_seconds(attempt)
                    self.logger.warning(
                        "block_detected",
                        source=self.source_name,
                        url=url,
                        reason=result.reason,
                        captcha=result.captcha,
                        honeypot=result.honeypot,
                        wait_seconds=wait,
                        attempt=attempt,
                    )

                    if result.honeypot:
                        raise RuntimeError(
                            f"Honeypot detected on {self.source_name} — aborting source"
                        )
                    if result.captcha:
                        raise RuntimeError(
                            f"CAPTCHA detected on {self.source_name} — marking blocked"
                        )
                    if attempt >= MAX_RETRIES:
                        raise RuntimeError(
                            f"Max retries reached for {self.source_name}: {result.reason}"
                        )

                    self._rotate_fingerprint()
                    await asyncio.sleep(wait)
                    continue

                # Pace after every successful response
                await pace(len(body))

                self.logger.info(
                    "http_get",
                    source=self.source_name,
                    url=url,
                    status=resp.status_code,
                    body_bytes=len(body),
                    attempt=attempt,
                )
                return resp.status_code, body, dict(resp.headers)

            except (httpx.TimeoutException, httpx.ConnectError) as e:
                wait = backoff_seconds(attempt)
                self.logger.warning(
                    "http_error",
                    source=self.source_name,
                    url=url,
                    error=str(e),
                    wait_seconds=wait,
                    attempt=attempt,
                )
                if attempt >= MAX_RETRIES:
                    raise RuntimeError(
                        f"{self.source_name} HTTP failed after {MAX_RETRIES} attempts: {e}"
                    ) from e
                await asyncio.sleep(wait)

        raise RuntimeError(f"{self.source_name}: _get exhausted retries for {url}")

    # ------------------------------------------------------------------
    # Normalised job dict — output contract (matches scraper output schema)
    # ------------------------------------------------------------------

    @staticmethod
    def _normalise_job(
        title: str,
        company: str,
        description_html: str,
        apply_url: str,
        source: str,
        location: Optional[str] = None,
        posted_at: Optional[str] = None,
        external_id: Optional[str] = None,
        salary_raw: Optional[str] = None,
    ) -> dict:
        return {
            "title": title.strip(),
            "company": company.strip(),
            "description": _strip_html(description_html),
            "description_html": description_html,
            "apply_url": apply_url.strip(),
            "source": source,
            "location": location,
            "posted_at": posted_at,
            "external_id": str(external_id) if external_id else None,
            "salary_raw": salary_raw,
        }

    # ------------------------------------------------------------------
    # Role filter — simple keyword match used by API scrapers
    # ------------------------------------------------------------------

    # Role synonym groups — if any term from the query matches a group,
    # titles containing OTHER terms from that group also match.
    # All security sub-disciplines are merged into one group so that any
    # security anchor token (cyber, infosec, …) expands to the full domain.
    _ROLE_SYNONYM_GROUPS: list[list[str]] = [
        [
            # Core security identifiers
            "security", "cybersecurity", "cyber", "infosec", "appsec", "devsecops",
            # Offensive / red team
            "pentest", "pentester", "penetration", "red team", "offensive security",
            "ethical hacker", "exploit", "bug bounty", "vulnerability",
            # Defensive / blue team
            "soc", "blue team", "detection engineer", "threat hunting", "threat hunter",
            "siem", "xdr", "edr", "soc analyst",
            # Threat intelligence
            "threat", "intelligence analyst", "threat analyst", "ioc",
            # Malware / forensics
            "malware", "reverse engineering", "forensics", "incident response", "dfir",
            # GRC
            "governance", "compliance", "grc", "audit",
        ],
        ["engineer", "developer", "swe", "software"],
        ["data scientist", "data science", "ml engineer", "machine learning", "ai engineer", "mlops"],
        ["devops", "platform engineer", "sre", "site reliability", "infrastructure"],
        ["cloud", "aws", "gcp", "azure", "cloud engineer", "cloud architect"],
    ]

    # Non-technical title signals — jobs with these title tokens are excluded
    # even if their description matches the role query (e.g. company describes
    # their own security engineers in every sales/marketing JD)
    _NON_TECHNICAL_TITLE_TOKENS: frozenset[str] = frozenset([
        "account director", "account executive", "account manager",
        "sales director", "sales manager", "sales engineer",  # sales engineer is ambiguous but usually non-IC
        "marketing", "growth", "demand generation",
        "recruiter", "talent acquisition", "hr ", "human resources",
        "legal", "paralegal", "counsel",
        "finance", "accounting", "controller",
        "office manager", "executive assistant", "coordinator",
        "public policy", "government affairs",
        "customer success", "customer support", "technical support",
        "learning experience", "instructional designer",
        "fraud analyst", "fraud investigator",
        "business development", "partner manager",
        "solutions architect",  # pre-sales, not IC engineering
        "fp&a", "financial planning", "financial analyst",
        "structures analyst", "business analyst", "operations analyst",
        "data analyst",  # distinguish from data scientist/ML roles
        "qa intern", "intern",
        "avp,", "avp ", "vp,", "vp ", "svp", "evp",  # executive / sales VP titles
        "associate account", "account executive",
        "director, product", "director of product",
        "project manager",
    ])

    # Tokens that are too broad to anchor a domain match on their own.
    # A title hit on ONLY these tokens is treated as weak — the role must also
    # contain a domain-specific anchor that appears in the title (or synonym
    # group), otherwise we fall through to the description check.
    _GENERIC_ROLE_TOKENS: frozenset[str] = frozenset([
        "analyst", "researcher", "engineer", "developer", "manager",
        "specialist", "consultant", "associate", "lead", "senior",
        "junior", "staff", "principal", "architect",
    ])

    @staticmethod
    def _matches_role(title: str, description: str, role: str) -> bool:
        """
        True if the job is relevant to the role query.
        Match logic:
          1. Empty role → always matches
          2. Non-technical title → always False (checked first)
          3. Role has domain-anchor tokens: title must contain an anchor or synonym
          4. Role is all-generic tokens: any title word match is sufficient
          5. Fallback: 2+ role tokens in description
        """
        if not role:
            return True
        # Normalize compound terms before tokenizing so "cyber security" →
        # "cybersecurity" (one token), not two independent tokens.
        try:
            from scrapers.role_normalizer import tokenize_role
            role_tokens = tokenize_role(role)
        except ImportError:
            role_tokens = [t.lower() for t in role.split() if len(t) > 2]
        if not role_tokens:
            return True
        title_lower = title.lower()

        # Reject non-technical titles before any positive match logic
        if any(nt in title_lower for nt in BaseScraper._NON_TECHNICAL_TITLE_TOKENS):
            return False

        def _word_match(needle: str, haystack: str) -> bool:
            """True if needle appears as a whole word (or phrase) in haystack."""
            return bool(re.search(r'(?<!\w)' + re.escape(needle) + r'(?!\w)', haystack))

        # Split into domain-specific anchors vs generic position words
        anchor_tokens = [t for t in role_tokens if t not in BaseScraper._GENERIC_ROLE_TOKENS]
        generic_tokens = [t for t in role_tokens if t in BaseScraper._GENERIC_ROLE_TOKENS]

        if anchor_tokens:
            # Role has domain anchors — require at least one anchor in title
            if any(_word_match(t, title_lower) for t in anchor_tokens):
                return True
            # Synonym expansion driven only by anchor tokens
            for group in BaseScraper._ROLE_SYNONYM_GROUPS:
                if any(t in group for t in anchor_tokens):
                    if any(_word_match(syn, title_lower) for syn in group):
                        return True
        else:
            # Role is entirely generic tokens (e.g. "Senior Engineer") —
            # any title word match is acceptable
            if any(_word_match(t, title_lower) for t in generic_tokens):
                return True
            for group in BaseScraper._ROLE_SYNONYM_GROUPS:
                if any(t in group for t in generic_tokens):
                    if any(_word_match(syn, title_lower) for syn in group):
                        return True

        # Description fallback — require 2+ role tokens anywhere in description
        desc_lower = description.lower()
        matched_in_desc = sum(1 for token in role_tokens if token in desc_lower)
        return matched_in_desc >= 2

    @property
    def jobs_fetched(self) -> int:
        return self._jobs_fetched


# ---------------------------------------------------------------------------
# HTML stripping
# ---------------------------------------------------------------------------

def _decode_body(resp: httpx.Response) -> str:
    """
    Decode response body respecting Content-Encoding.
    httpx stops auto-decompressing when the caller manually sets Accept-Encoding,
    so we decompress explicitly here.
    """
    encoding = resp.headers.get("content-encoding", "").lower()
    raw = resp.content  # always the raw bytes
    try:
        if "gzip" in encoding:
            return gzip.decompress(raw).decode("utf-8", errors="replace")
        if "deflate" in encoding:
            return zlib.decompress(raw).decode("utf-8", errors="replace")
        if "br" in encoding:
            try:
                import brotli
                return brotli.decompress(raw).decode("utf-8", errors="replace")
            except ImportError:
                pass
    except Exception:
        pass
    # Fallback: let httpx decode normally (works when Accept-Encoding not manually set)
    return resp.text


_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s{2,}")


def _strip_html(html: str) -> str:
    """Strip HTML tags and normalise whitespace."""
    if not html:
        return ""
    text = _TAG_RE.sub(" ", html)
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace(
        "&gt;", ">"
    ).replace("&nbsp;", " ").replace("&#39;", "'").replace("&quot;", '"')
    text = _WHITESPACE_RE.sub(" ", text)
    return text.strip()
