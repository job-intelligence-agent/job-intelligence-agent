from scrapers.base import BaseScraper


class LinkedInScraper(BaseScraper):
    """V2 only — interface defined, NOT activated in v1."""
    source_name = "linkedin"

    async def fetch(self, role: str, limit: int) -> list:
        raise NotImplementedError("LinkedIn scraper is a v2 feature and is not active in v1")
