import random
from typing import Dict

VIEWPORTS = [
    {"width": 1920, "height": 1080},
    {"width": 1440, "height": 900},
    {"width": 1366, "height": 768},
    {"width": 1280, "height": 800},
]

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]

TIMEZONES = ["America/New_York", "America/Chicago", "America/Los_Angeles", "America/Denver"]
LOCALES = ["en-US", "en-GB", "en-CA"]

_last_fingerprint: Dict = {}


def next_fingerprint() -> Dict:
    global _last_fingerprint
    while True:
        fp = {
            "viewport": random.choice(VIEWPORTS),
            "user_agent": random.choice(USER_AGENTS),
            "timezone": random.choice(TIMEZONES),
            "locale": random.choice(LOCALES),
        }
        if fp != _last_fingerprint:
            _last_fingerprint = fp
            return fp
