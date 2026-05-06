import httpx
from scrapers.base import BaseScraper
from services.logger import get_logger

logger = get_logger("scraper.greenhouse")


class GreenhouseScraper(BaseScraper):
    source_name = "greenhouse"
    BASE_URL = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"

    async def fetch(self, role: str, limit: int) -> list:
        # TODO: iterate known company greenhouse tokens, fetch jobs, filter by role
        return []
