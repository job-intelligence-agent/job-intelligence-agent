"""
Request pacer — gaussian-distributed delays that mimic human reading behaviour.
Never uses fixed sleep — uniform delays are trivially detectable by anti-bot systems.

Delay model:
  Short content  (< 500 chars)  → mean 1.2s, std 0.4s  (scanning a job card)
  Medium content (500–2000)     → mean 2.2s, std 0.7s  (reading a summary)
  Long content   (> 2000 chars) → mean 3.5s, std 1.1s  (reading a full JD)

3% chance of a long "reading pause" (8–15s) regardless of content length.
All delays clamped to a minimum of 0.3s — never instant.
"""
import asyncio
import random
import time
from dataclasses import dataclass


@dataclass
class PaceResult:
    delay_seconds: float
    pause_triggered: bool
    content_length: int


async def pace(content_length: int = 500) -> PaceResult:
    """
    Async sleep for a human-realistic duration based on content length.
    Returns PaceResult describing what was applied.
    """
    delay, pause = _compute_delay(content_length)
    await asyncio.sleep(delay)
    return PaceResult(
        delay_seconds=round(delay, 3),
        pause_triggered=pause,
        content_length=content_length,
    )


def pace_sync(content_length: int = 500) -> PaceResult:
    """Synchronous version for non-async scraper contexts."""
    delay, pause = _compute_delay(content_length)
    time.sleep(delay)
    return PaceResult(
        delay_seconds=round(delay, 3),
        pause_triggered=pause,
        content_length=content_length,
    )


def _compute_delay(content_length: int) -> tuple[float, bool]:
    """Return (delay_seconds, reading_pause_triggered)."""
    # Base delay from gaussian distribution matched to content length
    if content_length < 500:
        base = random.gauss(mu=1.2, sigma=0.4)
    elif content_length < 2000:
        base = random.gauss(mu=2.2, sigma=0.7)
    else:
        base = random.gauss(mu=3.5, sigma=1.1)

    # Clamp: never below 0.3s, never above 12s for base delay
    base = max(0.3, min(base, 12.0))

    # 3% chance of a long reading pause — simulates user distraction / careful reading
    pause_triggered = random.random() < 0.03
    if pause_triggered:
        pause_extra = random.uniform(8.0, 15.0)
        base += pause_extra

    return base, pause_triggered


def between_pages_delay() -> float:
    """
    Slightly longer delay between page navigations (vs between API calls).
    Mean 4s, std 1.5s. Used when navigating to a new search results page.
    """
    return max(1.5, random.gauss(mu=4.0, sigma=1.5))


def between_sources_delay() -> float:
    """
    Longer pause when switching between job sources.
    Simulates a user closing one tab and opening another.
    Mean 8s, std 2.5s.
    """
    return max(3.0, random.gauss(mu=8.0, sigma=2.5))
