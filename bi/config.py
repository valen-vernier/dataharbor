"""Configuration for Metabase provisioning."""

from __future__ import annotations

from urllib.parse import urlparse

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class MetabaseSettings(BaseSettings):
    """Environment-driven Metabase and warehouse connection settings."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    url: str = Field(default="http://localhost:3000", validation_alias="DH_METABASE_URL")
    admin_email: str = Field(default="admin@dataharbor.local", validation_alias="MB_ADMIN_EMAIL")
    admin_password: str = Field(default="DataHarbor123!", validation_alias="MB_ADMIN_PASSWORD")
    site_name: str = Field(default="DataHarbor", validation_alias="MB_SITE_NAME")
    site_locale: str = Field(default="es", validation_alias="MB_SITE_LOCALE")
    reader_url: str = Field(
        default="postgresql://dh_reader:reader_pw@localhost:5432/dataharbor",
        validation_alias="DH_READER_URL",
    )
    database_name: str = "DataHarbor Data Warehouse"
    collection_name: str = "DataHarbor"
    db_host: str | None = Field(default=None, validation_alias="DH_METABASE_DB_HOST")
    db_port: int | None = Field(default=None, validation_alias="DH_METABASE_DB_PORT")
    request_timeout: float = Field(default=60.0, validation_alias="DH_METABASE_TIMEOUT")

    def database_details(self) -> dict[str, object]:
        """Return the PostgreSQL connection details Metabase should use."""
        parsed = urlparse(self.reader_url)
        if parsed.scheme not in {"postgres", "postgresql"}:
            raise ValueError("DH_READER_URL must be a PostgreSQL URL")
        return {
            "host": self.db_host or parsed.hostname or "postgres",
            "port": self.db_port or parsed.port or 5432,
            "dbname": parsed.path.lstrip("/") or "dataharbor",
            "user": parsed.username or "dh_reader",
            "password": parsed.password or "",
            "ssl": False,
            "tunnel-enabled": False,
            "advanced-options": False,
        }


__all__ = ["MetabaseSettings"]
