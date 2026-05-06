from abc import ABC, abstractmethod
from typing import List


class BaseScraper(ABC):
    source_name: str = ""

    @abstractmethod
    async def fetch(self, role: str, limit: int) -> List[dict]:
        """Return list of raw job dicts with at minimum: title, company, description, apply_url, posted_at."""
