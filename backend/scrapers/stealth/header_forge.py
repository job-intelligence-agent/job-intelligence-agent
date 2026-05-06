"""
Header forge — builds complete, internally consistent HTTP header sets.
Headers must match the claimed browser fingerprint exactly.
Chrome fingerprints never send Firefox headers. Safari never sends Sec-CH-UA.
Inconsistent headers are a common bot detection signal.
"""
import re
from typing import Optional
from scrapers.stealth.fingerprint_rotator import Fingerprint


def forge(fingerprint: Fingerprint, referer: Optional[str] = None) -> dict:
    """
    Build a full header set consistent with the given fingerprint.
    Pass referer when navigating from one page to another (realistic).
    """
    if fingerprint.browser == "chrome":
        return _chrome_headers(fingerprint, referer)
    elif fingerprint.browser == "safari":
        return _safari_headers(fingerprint, referer)
    else:
        return _chrome_headers(fingerprint, referer)  # default to chrome


def _chrome_headers(fp: Fingerprint, referer: Optional[str]) -> dict:
    locale = fp.locale
    lang_q = f"{locale},{locale.split('-')[0]};q=0.9,en;q=0.8"

    # Chrome version extracted from UA string for Sec-CH-UA
    chrome_ver = _extract_chrome_version(fp.user_agent)
    platform_label = '"Windows"' if fp.platform == "Windows" else '"macOS"'

    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,"
                  "image/avif,image/webp,image/apng,*/*;q=0.8,"
                  "application/signed-exchange;v=b3;q=0.7",
        "Accept-Language": lang_q,
        "Accept-Encoding": "gzip, deflate, br, zstd",
        "Cache-Control": "max-age=0",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none" if not referer else "same-origin",
        "Sec-Fetch-User": "?1",
        "Sec-CH-UA": (
            f'"Chromium";v="{chrome_ver}", "Google Chrome";v="{chrome_ver}", '
            f'"Not-A.Brand";v="99"'
        ),
        "Sec-CH-UA-Mobile": "?0",
        "Sec-CH-UA-Platform": platform_label,
        "User-Agent": fp.user_agent,
    }

    if referer:
        headers["Referer"] = referer
        headers["Sec-Fetch-Site"] = "same-origin"

    return headers


def _safari_headers(fp: Fingerprint, referer: Optional[str]) -> dict:
    locale = fp.locale
    lang_q = f"{locale},{locale.split('-')[0]};q=0.9"

    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": lang_q,
        "Accept-Encoding": "gzip, deflate, br",
        "Cache-Control": "max-age=0",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none" if not referer else "same-origin",
        "User-Agent": fp.user_agent,
        # Safari does NOT send Sec-CH-UA headers
    }

    if referer:
        headers["Referer"] = referer
        headers["Sec-Fetch-Site"] = "same-origin"

    return headers


def forge_api(fingerprint: Fingerprint, origin: str) -> dict:
    """
    Header set for XHR/fetch API calls (e.g. Greenhouse JSON endpoints).
    Looks like a browser making an in-page API request.
    """
    locale = fingerprint.locale
    return {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": locale,
        "Accept-Encoding": "gzip, deflate, br",
        "Origin": origin,
        "Referer": origin + "/",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
        "User-Agent": fingerprint.user_agent,
    }


def _extract_chrome_version(user_agent: str) -> str:
    """Extract major Chrome version number from user agent string."""
    match = re.search(r"Chrome/(\d+)\.", user_agent)
    return match.group(1) if match else "124"
