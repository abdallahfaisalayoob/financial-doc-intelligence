"""Application settings (pydantic-settings).

Secrets come from the environment / .env. Engine selection is config-driven so
the open-source path is the default and cloud services are opt-in.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="FDI_", extra="ignore")

    app_name: str = "Financial Document Intelligence Platform"
    version: str = "0.1.0"
    environment: str = "local"

    # Infra
    database_url: str = "postgresql+psycopg://fdi:fdi@localhost:5432/fdi"
    redis_url: str = "redis://localhost:6379/0"
    s3_endpoint: str = "http://localhost:9000"
    s3_bucket: str = "fdi-documents"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"

    # Engines: "mock" (default, no external deps) or real engines.
    ocr_engine: str = "mock"  # mock | paddleocr
    llm_extractor: str = "mock"  # mock | claude

    # Anthropic (only used when llm_extractor == "claude")
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-opus-4-8"

    # Trust thresholds
    confidence_threshold: float = 0.7
    near_duplicate_threshold: float = 0.92

    # Encryption at rest (falls back to jwt_secret if unset)
    encryption_key: str | None = None

    # Auth
    jwt_secret: str = "change-me-in-prod"
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 60


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
