from scrapers.base import BaseScraper
from services.logger import get_logger

logger = get_logger("scraper.workday")


class WorkdayScraper(BaseScraper):
    source_name = "workday"

    async def fetch(self, role: str, limit: int) -> list:
        # TODO: Playwright-based scraper with stealth layer
        return []
