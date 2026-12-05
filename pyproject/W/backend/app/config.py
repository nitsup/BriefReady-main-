"""Environment-backed configuration with safe defaults and no dotenv dependency."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from process environment variables."""

    model_config = SettingsConfigDict(
        env_file=None,
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "BriefReady API"
    app_version: str = "1.0.0"
    database_url: str | None = None
    admin_api_key: str = "briefready-dev-admin"
    ai_provider: str = "mock"
    adaption_api_key: str | None = None
    adaption_model: str | None = None
    adaption_timeout_seconds: float = Field(default=30.0, ge=1, le=180)
    cors_origins: str = ""
    max_request_characters: int = Field(default=20_000, ge=100, le=100_000)

    @property
    def cors_origin_list(self) -> list[str]:
        """Return configured CORS origins, omitting whitespace-only entries."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings; tests may clear the cache to reload their environment."""
    return Settings()
