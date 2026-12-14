"""Environment-backed configuration with safe defaults and no dotenv dependency."""

from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator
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
    supabase_url: AnyHttpUrl | None = None
    supabase_anon_key: SecretStr | None = None
    supabase_jwt_audience: str = "authenticated"
    e2_ip_hash_secret: SecretStr | None = None
    e2_worker_database_url: SecretStr | None = None
    e2_document_bucket: Literal["briefready-e2-documents"] = "briefready-e2-documents"
    e2_document_max_bytes: int = Field(default=10_485_760, ge=1, le=10_485_760)
    admin_api_key: str = "briefready-dev-admin"
    ai_provider: str = "mock"
    adaption_api_key: str | None = None
    adaption_model: str | None = None
    adaption_timeout_seconds: float = Field(default=30.0, ge=1, le=180)
    cors_origins: str = ""
    max_request_characters: int = Field(default=20_000, ge=100, le=100_000)

    @field_validator("supabase_url")
    @classmethod
    def require_https_supabase_url(
        cls,
        value: AnyHttpUrl | None,
    ) -> AnyHttpUrl | None:
        if value is not None and value.scheme != "https":
            raise ValueError("SUPABASE_URL must use HTTPS.")
        return value

    @property
    def supabase_auth_issuer(self) -> str | None:
        """Return the expected issuer for Supabase Auth access tokens."""
        if self.supabase_url is None:
            return None
        return f"{str(self.supabase_url).rstrip('/')}/auth/v1"

    @property
    def supabase_jwks_url(self) -> str | None:
        """Return the Supabase Auth JSON Web Key Set endpoint."""
        issuer = self.supabase_auth_issuer
        return f"{issuer}/.well-known/jwks.json" if issuer else None

    @property
    def cors_origin_list(self) -> list[str]:
        """Return configured CORS origins, omitting whitespace-only entries."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings; tests may clear the cache to reload their environment."""
    return Settings()
