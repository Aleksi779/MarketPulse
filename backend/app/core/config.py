from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / "backend" / ".env", PROJECT_ROOT / ".env"),
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "MarketPulse"
    environment: str = "development"
    secret_key: str = ""
    access_token_minutes: int = Field(default=60, ge=5, le=1440)
    database_url: str = "postgresql+asyncpg://postgres:password@localhost:5432/marketpulse"
    supabase_database_url: str = ""
    database_ssl_required: bool = False
    sql_echo: bool = False
    frontend_url: str = "http://localhost:3000"
    allowed_origins: str = "http://localhost:3000"
    log_level: str = "INFO"
    log_format: str = "json"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_daily_request_limit: int = Field(default=100, ge=1, le=10000)

    telegram_bot_token: str = ""
    telegram_bot_username: str = "ParsersTestbot"
    telegram_webhook_secret: str = ""

    scheduler_enabled: bool = True
    seed_demo_data: bool = False
    default_collection_timeout: float = Field(default=20.0, ge=3.0, le=120.0)
    max_response_bytes: int = Field(default=5_000_000, ge=100_000, le=25_000_000)
    request_user_agent: str = "MarketPulse/1.0 (+https://marketpulse.local; public-data collector)"
    allow_private_sources: bool = False

    @field_validator("database_url", mode="before")
    @classmethod
    def choose_database_url(cls, value: object) -> str:
        configured = str(value or "")
        if configured.startswith("postgres://"):
            return configured.replace("postgres://", "postgresql+asyncpg://", 1)
        if configured.startswith("postgresql://"):
            return configured.replace("postgresql://", "postgresql+asyncpg://", 1)
        return configured

    @model_validator(mode="after")
    def prefer_supabase_database(self):
        configured = self.supabase_database_url or os.getenv("SUPABASE_DATABASE_URL", "")
        if configured:
            self.database_url = configured
        value = self.database_url
        if value.startswith("postgres://"):
            value = value.replace("postgres://", "postgresql+asyncpg://", 1)
        elif value.startswith("postgresql://"):
            value = value.replace("postgresql://", "postgresql+asyncpg://", 1)
        if not value.startswith("postgresql+asyncpg://"):
            self.database_ssl_required = False
            self.database_url = value
            return self
        parsed = urlsplit(value)
        query = parse_qsl(parsed.query, keep_blank_values=True)
        ssl_modes = {item.lower() for key, item in query if key.lower() == "sslmode"}
        host_is_supabase = "supabase" in (parsed.hostname or "").lower()
        self.database_ssl_required = bool(ssl_modes & {"require", "verify-ca", "verify-full"}) or host_is_supabase
        query = [(key, item) for key, item in query if key.lower() != "sslmode"]
        self.database_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))
        return self

    @property
    def cors_origins(self) -> list[str]:
        values = [item.strip() for item in self.allowed_origins.split(",") if item.strip()]
        if self.frontend_url not in values:
            values.append(self.frontend_url)
        return values


settings = Settings()


def validate_runtime_settings() -> None:
    if len(settings.secret_key.encode("utf-8")) < 32:
        raise RuntimeError("SECRET_KEY must contain at least 32 bytes")

