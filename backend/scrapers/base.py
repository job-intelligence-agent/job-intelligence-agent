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
    # titles containing OTHER terms from that group also match
    _ROLE_SYNONYM_GROUPS: list[list[str]] = [
        ["security", "cybersecurity", "cyber", "infosec", "appsec", "devsecops", "soc", "pentest", "red team", "blue team"],
        # Penetration testing / offensive security cluster
        ["penetration", "pentester", "pentest", "pen test", "red team", "offensive security",
         "ethical hacker", "vulnerability researcher", "exploit", "bug bounty"],
        ["engineer", "developer", "swe", "software"],
        ["data scientist", "data science", "ml engineer", "machine learning", "ai engineer", "mlops"],
        ["devops", "platform engineer", "sre", "site reliability", "infrastructure"],
        ["cloud", "aws", "gcp", "azure", "cloud engineer", "cloud architect"],
        ["analyst", "researcher", "threat analyst", "intelligence analyst"],
        # Additional security specialisms
        ["threat hunting", "threat hunter", "detection engineer", "siem", "xdr", "edr", "soc analyst"],
        ["malware", "reverse engineering", "forensics", "incident response", "dfir"],
        ["governance", "compliance", "risk", "grc", "audit", "policy"],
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
        "qa intern", "intern",
        "avp,", "avp ", "vp,", "vp ", "svp", "evp",  # executive / sales VP titles
        "associate account", "account executive",
        "director, product", "director of product",
        "project manager",
    ])

    @staticmethod
    def _matches_role(title: str, description: str, role: str) -> bool:
        """
        True if the job is relevant to the role query.
        Match logic:
          1. Empty role → always matches
          2. Any role token in job title → match
          3. Role token belongs to a synonym group and title contains a synonym → match
          4. 2+ role tokens in description → match (blocked if title is non-technical)
        """
        if not role:
            return True
        role_tokens = [t.lower() for t in role.split() if len(t) > 2]
        if not role_tokens:
            return True
        title_lower = title.lower()

        def _word_match(needle: str, haystack: str) -> bool:
            """True if needle appears as a whole word (or phrase) in haystack."""
            return bool(re.search(r'(?<!\w)' + re.escape(needle) + r'(?!\w)', haystack))

        # Direct title match — whole-word only to avoid "soc" matching "associate"
        if any(_word_match(token, title_lower) for token in role_tokens):
            return True

        # Synonym group expansion — e.g. "cyber" query also matches "security" in title
        for group in BaseScraper._ROLE_SYNONYM_GROUPS:
            if any(token in group for token in role_tokens):
                if any(_word_match(synonym, title_lower) for synonym in group):
                    return True

        # Description match — require 2+ distinct keywords
        # Skip if title is clearly non-technical (sales, marketing, legal, etc.)
        if any(nt in title_lower for nt in BaseScraper._NON_TECHNICAL_TITLE_TOKENS):
            return False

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
