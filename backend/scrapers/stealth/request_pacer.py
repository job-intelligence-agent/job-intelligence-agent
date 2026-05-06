import asyncio
import random


async def pace(content_length: int = 500):
    """Gaussian-distributed delay based on content length."""
    if content_length < 300:
        delay = random.gauss(1.2, 0.4)
    else:
        delay = random.gauss(3.5, 1.1)

    delay = max(0.3, delay)

    # Simulate occasional long reading pause (3% probability)
    if random.random() < 0.03:
        delay += random.uniform(8, 15)

    await asyncio.sleep(delay)
