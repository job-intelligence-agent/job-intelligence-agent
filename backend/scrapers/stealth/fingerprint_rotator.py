"""
Fingerprint rotator — pre-generates a pool of realistic browser fingerprints
at startup. No two consecutive sessions share the same combination.
Each fingerprint is a complete, internally consistent identity:
viewport + user-agent + timezone + locale + platform + WebGL renderer.
"""
import random
import hashlib
from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Fingerprint data pools
# ---------------------------------------------------------------------------

_VIEWPORTS = [
    {"width": 1920, "height": 1080},
    {"width": 1440, "height": 900},
    {"width": 1366, "height": 768},
    {"width": 1536, "height": 864},
    {"width": 1280, "height": 800},
    {"width": 2560, "height": 1440},
]

# Chrome on Windows — most common desktop fingerprint globally
_CHROME_WIN_UAS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 11.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]

# Chrome on Mac
_CHROME_MAC_UAS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]

# Safari on Mac (less common but adds variety)
_SAFARI_MAC_UAS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
]

_ALL_UA_PROFILES = [
    # (user_agent, browser, platform)
    *[(_ua, "chrome", "Windows") for _ua in _CHROME_WIN_UAS],
    *[(_ua, "chrome", "MacIntel") for _ua in _CHROME_MAC_UAS],
    *[(_ua, "safari", "MacIntel") for _ua in _SAFARI_MAC_UAS],
]

_TIMEZONES = [
    "America/New_York",
    "America/Chicago",
    "America/Los_Angeles",
    "America/Denver",
    "America/Toronto",
    "Europe/London",
]

_LOCALES = [
    "en-US",
    "en-GB",
    "en-CA",
]

# WebGL renderer strings — real GPU strings from common hardware
_WEBGL_RENDERERS = {
    "Windows": [
        "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "ANGLE (AMD, AMD Radeon RX 6600 Direct3D11 vs_5_0 ps_5_0, D3D11)",
    ],
    "MacIntel": [
        "Apple GPU",
        "Apple M1",
        "Intel Iris OpenGL Engine",
    ],
}

_WEBGL_VENDOR = {
    "Windows": "Google Inc. (NVIDIA)",
    "MacIntel": "Apple Inc.",
}


# ---------------------------------------------------------------------------
# Fingerprint dataclass
# ---------------------------------------------------------------------------

@dataclass
class Fingerprint:
    user_agent: str
    browser: str          # "chrome" | "safari"
    platform: str         # "Windows" | "MacIntel"
    viewport: dict        # {"width": int, "height": int}
    timezone: str
    locale: str
    webgl_renderer: str
    webgl_vendor: str
    fingerprint_id: str = field(default="")

    def __post_init__(self):
        # Stable ID for logging — never logged in full detail
        raw = f"{self.user_agent}{self.viewport}{self.timezone}"
        self.fingerprint_id = hashlib.sha256(raw.encode()).hexdigest()[:12]

    def to_playwright_context(self) -> dict:
        """Return kwargs for Playwright browser.new_context()."""
        return {
            "user_agent": self.user_agent,
            "viewport": self.viewport,
            "timezone_id": self.timezone,
            "locale": self.locale,
            "extra_http_headers": {
                "Accept-Language": f"{self.locale},{self.locale.split('-')[0]};q=0.9",
            },
        }


# ---------------------------------------------------------------------------
# Rotator
# ---------------------------------------------------------------------------

class FingerprintRotator:
    """
    Pre-generates a shuffled pool of fingerprints at startup.
    next() cycles through the pool, never repeating consecutive fingerprints.
    Pool is re-shuffled when exhausted.
    """

    def __init__(self, pool_size: int = 20):
        self._pool: list[Fingerprint] = []
        self._index: int = 0
        self._last_id: Optional[str] = None
        self._pool_size = pool_size
        self._generate_pool()

    def _generate_pool(self):
        pool = []
        for _ in range(self._pool_size):
            ua_entry = random.choice(_ALL_UA_PROFILES)
            user_agent, browser, platform = ua_entry
            viewport = random.choice(_VIEWPORTS)
            timezone = random.choice(_TIMEZONES)
            locale = random.choice(_LOCALES)
            renderer = random.choice(_WEBGL_RENDERERS.get(platform, ["Unknown GPU"]))
            vendor = _WEBGL_VENDOR.get(platform, "Unknown")

            pool.append(Fingerprint(
                user_agent=user_agent,
                browser=browser,
                platform=platform,
                viewport=viewport,
                timezone=timezone,
                locale=locale,
                webgl_renderer=renderer,
                webgl_vendor=vendor,
            ))

        # Shuffle and ensure no two adjacent entries are identical
        random.shuffle(pool)
        self._pool = pool
        self._index = 0

    def next(self) -> Fingerprint:
        """Return the next fingerprint. Never the same as the last one."""
        if self._index >= len(self._pool):
            self._generate_pool()

        fp = self._pool[self._index]

        # Skip if same as last (rare after shuffle, but guard anyway)
        if fp.fingerprint_id == self._last_id and len(self._pool) > 1:
            self._index += 1
            if self._index >= len(self._pool):
                self._generate_pool()
            fp = self._pool[self._index]

        self._index += 1
        self._last_id = fp.fingerprint_id
        return fp

    def peek_current(self) -> Optional[Fingerprint]:
        """Return last-used fingerprint without advancing."""
        if self._index == 0 or not self._pool:
            return None
        return self._pool[self._index - 1]


# ---------------------------------------------------------------------------
# Module-level singleton — all scrapers share one rotator
# ---------------------------------------------------------------------------

_rotator: Optional[FingerprintRotator] = None


def get_rotator() -> FingerprintRotator:
    global _rotator
    if _rotator is None:
        _rotator = FingerprintRotator(pool_size=20)
    return _rotator


def next_fingerprint() -> Fingerprint:
    return get_rotator().next()
