from functools import lru_cache
from typing import Literal

from pydantic import PostgresDsn, RedisDsn, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration loaded from the environment, never from client input."""

    model_config = SettingsConfigDict(case_sensitive=False, env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_name: str = "recall-radar-api"
    database_url: PostgresDsn
    database_migration_url: PostgresDsn | None = None
    redis_url: RedisDsn
    s3_endpoint_url: str = "http://localhost:8334"
    s3_public_endpoint_url: str = "http://localhost:8334"
    s3_access_key: str = "recall-radar-local"
    s3_secret_key: str = "recall-radar-local-secret-change-me"
    s3_bucket_name: str = "recallradar-dev"
    s3_presign_ttl_seconds: int = 300
    cors_origins: str = "http://localhost:3000"
    jwt_access_token_secret: str = "local-development-secret-change-before-shared-use"
    jwt_access_token_ttl_minutes: int = 15
    jwt_refresh_token_ttl_days: int = 30
    password_reset_token_ttl_minutes: int = 30
    document_max_upload_bytes: int = 10 * 1024 * 1024
    document_max_processing_attempts: int = 3
    ai_primary_model: str | None = None
    ai_ollama_model: str = "ollama/qwen3.5:9b"
    ai_embedding_model: str = "ollama/nomic-embed-text"
    ai_ollama_api_base: str = "http://localhost:11434"
    ai_gateway_timeout_seconds: int = 30
    ai_enable_real_model: bool = False
    ai_ollama_num_ctx: int = 8192
    sentry_dsn: str | None = None
    sentry_traces_sample_rate: float = 0.0
    otel_exporter_otlp_endpoint: str | None = None
    otel_service_name: str = "recall-radar-api"

    @model_validator(mode="after")
    def production_secrets_must_not_use_local_default(self) -> Settings:
        if (
            self.app_env in {"staging", "production"}
            and self.jwt_access_token_secret == "local-development-secret-change-before-shared-use"
        ):
            raise ValueError("JWT_ACCESS_TOKEN_SECRET must be set outside local development")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    # Values are required at runtime and supplied through the deployment environment.
    return Settings()  # type: ignore[call-arg]
