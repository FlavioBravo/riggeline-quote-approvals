from datetime import datetime
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = "sqlite+aiosqlite:///./ridgeline.db"
    STOCK_API_URL: str = "http://localhost:8080"
    REFERENCE_TIME: str = "2026-10-12T09:30:00-05:00"
    REPORTING_DB_DIR: str = "data-pack_platform/reporting_db"
    DRAFTS_PATH: str = "data-pack_platform/draft_quotes.json"
    APPROVAL_RULES_PATH: str = "config/approval_rules.yml"
    OUTPUT_PATH: str = "outputs/routing_results.json"

    def reference_now(self) -> datetime:
        return datetime.fromisoformat(self.REFERENCE_TIME)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
