from scrapers.base import BaseScraper
from services.logger import get_logger

logger = get_logger("scraper.indeed")


class IndeedScraper(BaseScraper):
    source_name = "indeed"

    async def fetch(self, role: str, limit: int) -> list:
        # TODO: Playwright-based scraper with stealth layer
        return []
