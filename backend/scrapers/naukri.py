from scrapers.base import BaseScraper
from services.logger import get_logger

logger = get_logger("scraper.naukri")


class NaukriScraper(BaseScraper):
    source_name = "naukri"

    async def fetch(self, role: str, limit: int) -> list:
        # TODO: Playwright-based scraper with stealth layer
        return []
