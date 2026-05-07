"""
Fingerprint rotator — generates a fresh, internally-consistent browser
fingerprint for every Playwright session (Improvement 11).

Why procedural rather than pooled
---------------------------------
A static pool of 20 fingerprints reused from the same IP creates a
detectable pattern. After 20-30 scans the target's bot-detection has seen
every fingerprint we own. Procedural generation produces a unique
combination each time while keeping fields internally consistent (UA's
platform matches the WebGL vendor matches the timezone's region, etc.).

A small "recent fingerprints" ring buffer prevents the same hash showing
up twice within the last ~50 calls.
"""
from __future__ import annotations

import hashlib
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Real browser versions — curated quarterly. Each entry is one combination
# of (browser, version, OS) that was actually shipped and remains in wide use.
# Adding new entries here is the maintenance path; do NOT randomly synthesise
# version strings (detection systems flag implausible UAs immediately).
# ---------------------------------------------------------------------------

# (user_agent, browser, platform, sec_ch_ua, sec_ch_ua_platform)
_BROWSER_VERSIONS: list[tuple[str, str, str, str, str]] = [
    # Chrome on Windows
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
        "chrome", "Windows",
        '"Chromium";v="130", "Google Chrome";v="130", "Not?A_Brand";v="99"',
        '"Windows"',
    ),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
        "chrome", "Windows",
        '"Chromium";v="129", "Google Chrome";v="129", "Not?A_Brand";v="99"',
        '"Windows"',
    ),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "chrome", "Windows",
        '"Chromium";v="128", "Google Chrome";v="128", "Not?A_Brand";v="99"',
        '"Windows"',
    ),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36",
        "chrome", "Windows",
        '"Chromium";v="127", "Google Chrome";v="127", "Not?A_Brand";v="99"',
        '"Windows"',
    ),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "chrome", "Windows",
        '"Chromium";v="126", "Google Chrome";v="126", "Not?A_Brand";v="99"',
        '"Windows"',
    ),
    (
        "Mozilla/5.0 (Windows NT 11.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
        "chrome", "Windows",
        '"Chromium";v="130", "Google Chrome";v="130", "Not?A_Brand";v="99"',
        '"Windows"',
    ),
    # Chrome on macOS
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
        "chrome", "MacIntel",
        '"Chromium";v="130", "Google Chrome";v="130", "Not?A_Brand";v="99"',
        '"macOS"',
    ),
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
        "chrome", "MacIntel",
        '"Chromium";v="129", "Google Chrome";v="129", "Not?A_Brand";v="99"',
        '"macOS"',
    ),
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "chrome", "MacIntel",
        '"Chromium";v="128", "Google Chrome";v="128", "Not?A_Brand";v="99"',
        '"macOS"',
    ),
    # Edge on Windows
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0",
        "edge", "Windows",
        '"Chromium";v="130", "Microsoft Edge";v="130", "Not?A_Brand";v="99"',
        '"Windows"',
    ),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36 Edg/129.0.0.0",
        "edge", "Windows",
        '"Chromium";v="129", "Microsoft Edge";v="129", "Not?A_Brand";v="99"',
        '"Windows"',
    ),
    # Firefox on Windows
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:130.0) Gecko/20100101 Firefox/130.0",
        "firefox", "Windows", "", '"Windows"',
    ),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:129.0) Gecko/20100101 Firefox/129.0",
        "firefox", "Windows", "", '"Windows"',
    ),
    # Firefox on macOS
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.5; rv:130.0) Gecko/20100101 Firefox/130.0",
        "firefox", "MacIntel", "", '"macOS"',
    ),
    # Safari on macOS
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
        "safari", "MacIntel", "", '"macOS"',
    ),
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
        "safari", "MacIntel", "", '"macOS"',
    ),
]


# Realistic viewports per platform — desktop sizes commonly reported by
# Statcounter / Cloudflare Radar. Mobile/tablet ranges intentionally absent;
# our scrapers always present as desktop.
_VIEWPORTS_BY_PLATFORM: dict[str, list[dict]] = {
    "Windows": [
        {"width": 1920, "height": 1080},
        {"width": 1536, "height": 864},
        {"width": 1366, "height": 768},
        {"width": 1280, "height": 720},
        {"width": 2560, "height": 1440},
    ],
    "MacIntel": [
        {"width": 1440, "height": 900},
        {"width": 1680, "height": 1050},
        {"width": 1920, "height": 1080},
        {"width": 2560, "height": 1600},
        {"width": 1512, "height": 982},  # MBP 14"
    ],
}


# Timezone weighting roughly matches actual desktop traffic.
_TIMEZONES_WEIGHTED: list[tuple[str, int]] = [
    ("America/New_York", 30),
    ("America/Chicago", 15),
    ("America/Los_Angeles", 25),
    ("America/Denver", 8),
    ("America/Toronto", 8),
    ("Europe/London", 10),
    ("Europe/Berlin", 4),
]


# Locale tied loosely to timezone region so the combination doesn't
# scream "datacenter" (e.g. Asia/Kolkata + en-US-only is suspicious).
_TIMEZONE_LOCALES: dict[str, list[str]] = {
    "America/New_York":   ["en-US"],
    "America/Chicago":    ["en-US"],
    "America/Los_Angeles":["en-US"],
    "America/Denver":     ["en-US"],
    "America/Toronto":    ["en-CA", "en-US"],
    "Europe/London":      ["en-GB"],
    "Europe/Berlin":      ["en-GB", "en-US"],
}


# Real GPU strings from common consumer hardware. WebGL renderer fingerprint
# is one of the most-watched signals; using plausible strings matters.
_WEBGL_RENDERERS: dict[str, list[tuple[str, str]]] = {
    # platform → list of (vendor, renderer)
    "Windows": [
        ("Google Inc. (NVIDIA)", "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)"),
        ("Google Inc. (NVIDIA)", "ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Direct3D11 vs_5_0 ps_5_0, D3D11)"),
        ("Google Inc. (Intel)",  "ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0, D3D11)"),
        ("Google Inc. (Intel)",  "ANGLE (Intel, Intel(R) Iris(R) Xe Graphics Direct3D11 vs_5_0 ps_5_0, D3D11)"),
        ("Google Inc. (AMD)",    "ANGLE (AMD, AMD Radeon RX 6600 Direct3D11 vs_5_0 ps_5_0, D3D11)"),
    ],
    "MacIntel": [
        ("Apple Inc.", "Apple GPU"),
        ("Apple Inc.", "Apple M1"),
        ("Apple Inc.", "Apple M1 Pro"),
        ("Apple Inc.", "Apple M2"),
        ("Apple Inc.", "Apple M3"),
        ("Intel Inc.", "Intel Iris OpenGL Engine"),
    ],
}


# ---------------------------------------------------------------------------
# Fingerprint dataclass — same public contract as before so all callers work
# ---------------------------------------------------------------------------

@dataclass
class Fingerprint:
    user_agent: str
    browser: str          # "chrome" | "firefox" | "safari" | "edge"
    platform: str         # "Windows" | "MacIntel"
    viewport: dict
    timezone: str
    locale: str
    webgl_renderer: str
    webgl_vendor: str
    sec_ch_ua: str = ""           # Client Hints — empty for non-Chromium
    sec_ch_ua_platform: str = ""
    fingerprint_id: str = field(default="")

    def __post_init__(self):
        raw = f"{self.user_agent}|{self.viewport}|{self.timezone}|{self.webgl_renderer}"
        self.fingerprint_id = hashlib.sha256(raw.encode()).hexdigest()[:12]

    def to_playwright_context(self) -> dict:
        """Return kwargs for Playwright browser.new_context()."""
        headers = {
            "Accept-Language": f"{self.locale},{self.locale.split('-')[0]};q=0.9",
        }
        if self.sec_ch_ua:
            headers["Sec-CH-UA"] = self.sec_ch_ua
            headers["Sec-CH-UA-Mobile"] = "?0"
            headers["Sec-CH-UA-Platform"] = self.sec_ch_ua_platform
        return {
            "user_agent": self.user_agent,
            "viewport": self.viewport,
            "timezone_id": self.timezone,
            "locale": self.locale,
            "extra_http_headers": headers,
        }


# ---------------------------------------------------------------------------
# Procedural generator
# ---------------------------------------------------------------------------

def _weighted_choice(items: list[tuple[str, int]]) -> str:
    """Pick a weighted item — used for timezone selection."""
    total = sum(w for _, w in items)
    r = random.uniform(0, total)
    upto = 0
    for value, weight in items:
        upto += weight
        if upto >= r:
            return value
    return items[-1][0]


def generate_fingerprint() -> Fingerprint:
    """Procedurally generate one realistic, internally-consistent fingerprint."""
    user_agent, browser, platform, sec_ch_ua, sec_ch_ua_platform = (
        random.choice(_BROWSER_VERSIONS)
    )
    viewport = random.choice(_VIEWPORTS_BY_PLATFORM[platform])
    timezone = _weighted_choice(_TIMEZONES_WEIGHTED)
    locale = random.choice(_TIMEZONE_LOCALES.get(timezone, ["en-US"]))
    vendor, renderer = random.choice(_WEBGL_RENDERERS[platform])

    return Fingerprint(
        user_agent=user_agent,
        browser=browser,
        platform=platform,
        viewport=viewport,
        timezone=timezone,
        locale=locale,
        webgl_renderer=renderer,
        webgl_vendor=vendor,
        sec_ch_ua=sec_ch_ua,
        sec_ch_ua_platform=sec_ch_ua_platform,
    )


# ---------------------------------------------------------------------------
# Rotator — keeps a small ring of recent ids so we don't repeat too soon
# ---------------------------------------------------------------------------

_RECENT_RING_SIZE = 50


class FingerprintRotator:
    """
    Procedural rotator. Each call to `next()` generates a fresh fingerprint;
    the only constraint is that the new fingerprint_id must not appear in the
    last `_RECENT_RING_SIZE` ids returned. After ~50 retries (vanishingly
    unlikely with a curated 16-version × 5-viewport × ~7-tz space), it
    accepts the first repeat to avoid an infinite loop.
    """

    def __init__(self, recent_size: int = _RECENT_RING_SIZE):
        self._recent: deque[str] = deque(maxlen=recent_size)
        self._last: Optional[Fingerprint] = None

    def next(self) -> Fingerprint:
        for _ in range(50):
            fp = generate_fingerprint()
            if fp.fingerprint_id not in self._recent:
                self._recent.append(fp.fingerprint_id)
                self._last = fp
                return fp
        # Pathological collision — accept anyway.
        fp = generate_fingerprint()
        self._recent.append(fp.fingerprint_id)
        self._last = fp
        return fp

    def peek_current(self) -> Optional[Fingerprint]:
        return self._last


# ---------------------------------------------------------------------------
# Module-level singleton — all scrapers share one rotator
# ---------------------------------------------------------------------------

_rotator: Optional[FingerprintRotator] = None


def get_rotator() -> FingerprintRotator:
    global _rotator
    if _rotator is None:
        _rotator = FingerprintRotator()
    return _rotator


def next_fingerprint() -> Fingerprint:
    return get_rotator().next()
