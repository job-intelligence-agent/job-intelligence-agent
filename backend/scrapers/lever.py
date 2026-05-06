import httpx
from scrapers.base import BaseScraper
from services.logger import get_logger

logger = get_logger("scraper.lever")


class LeverScraper(BaseScraper):
    source_name = "lever"
    BASE_URL = "https://api.lever.co/v0/postings/{company}?mode=json"

    async def fetch(self, role: str, limit: int) -> list:
        # TODO: iterate known company lever slugs, fetch, filter by role keyword
        return []
