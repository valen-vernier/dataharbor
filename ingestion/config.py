"""Runtime configuration, loaded from environment variables (never committed)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven settings. See ``.env.example`` for the keys."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    tenant: str = Field(default="demo", validation_alias="DH_TENANT")

    admin_url: str = Field(
        default="postgresql://postgres:postgres@localhost:5432/dataharbor",
        validation_alias="DH_ADMIN_URL",
    )
    ingest_url: str = Field(
        default="postgresql://dh_ingest:ingest_pw@localhost:5432/dataharbor",
        validation_alias="DH_INGEST_URL",
    )
    transform_url: str = Field(
        default="postgresql://dh_transform:transform_pw@localhost:5432/dataharbor",
        validation_alias="DH_TRANSFORM_URL",
    )
    reader_url: str = Field(
        default="postgresql://dh_reader:reader_pw@localhost:5432/dataharbor",
        validation_alias="DH_READER_URL",
    )

    data_dir: Path = Field(default=Path("data"), validation_alias="DH_DATA_DIR")
    incoming_dir: Path = Field(default=Path("data/incoming"), validation_alias="DH_INCOMING_DIR")
    contracts_dir: Path = Field(default=Path("contracts"), validation_alias="DH_CONTRACTS_DIR")

    api_base_url: str = Field(default="http://localhost:8099", validation_alias="DH_API_BASE_URL")
    api_token: str = Field(default="demo-token", validation_alias="DH_API_TOKEN")
    api_page_size: int = Field(default=100, validation_alias="DH_API_PAGE_SIZE")
    api_rate_limit_per_sec: float = Field(default=10.0, validation_alias="DH_API_RATE_LIMIT")

    reconciliation_every_runs: int = Field(
        default=7, validation_alias="DH_RECONCILIATION_EVERY"
    )

    smtp_host: str = Field(default="", validation_alias="DH_SMTP_HOST")
    smtp_port: int = Field(default=587, validation_alias="DH_SMTP_PORT")
    smtp_user: str = Field(default="", validation_alias="DH_SMTP_USER")
    smtp_password: str = Field(default="", validation_alias="DH_SMTP_PASSWORD")
    alert_email_to: str = Field(default="", validation_alias="DH_ALERT_EMAIL_TO")
    alert_webhook_url: str = Field(default="", validation_alias="DH_ALERT_WEBHOOK_URL")
    telegram_bot_token: str = Field(default="", validation_alias="DH_TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str = Field(default="", validation_alias="DH_TELEGRAM_CHAT_ID")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached settings singleton."""
    return Settings()
