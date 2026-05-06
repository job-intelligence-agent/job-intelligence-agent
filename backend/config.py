from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    APP_ENV: str = "development"
    APP_PORT: int = 8000
    FRONTEND_PORT: int = 5173
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str = "sqlite+aiosqlite:///./data/jia.db"
    REDIS_URL: str = "redis://redis:6379/0"

    OPENROUTER_API_KEYS: str = ""
    LLM_MODEL: str = "openai/gpt-4o-mini"

    DAILY_SPEND_CAP_USD: float = 5.00
    SCAN_SPEND_CAP_USD: float = 2.00

    DEFAULT_SCAN_TIER: int = 50
    SCAN_COOLDOWN_MINUTES: int = 10

    PLAYWRIGHT_HEADLESS: bool = True
    PLAYWRIGHT_TIMEOUT_MS: int = 30000

    @property
    def api_keys(self) -> List[str]:
        return [k.strip() for k in self.OPENROUTER_API_KEYS.split(",") if k.strip()]

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
