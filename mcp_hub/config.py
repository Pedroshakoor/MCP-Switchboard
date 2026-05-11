"""
mcp_hub/config.py
─────────────────
Central configuration loaded from environment variables / .env file.
All settings are validated at startup via Pydantic Settings.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ──────────────────────────────────────────────────────────
    app_name: str = "MCP Hub"
    app_version: str = "0.1.0"
    debug: bool = False
    secret_key: str = "change-me-in-production"
    allowed_hosts: str = "*"

    # ── Server ────────────────────────────────────────────────────────────────
    host: str = "0.0.0.0"
    port: int = 8000

    # ── Database ──────────────────────────────────────────────────────────────
    database_url: str = "sqlite+aiosqlite:///./mcp_hub.db"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    # ── Auth / JWT ────────────────────────────────────────────────────────────
    jwt_secret_key: str = "change-me-jwt-secret"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 30

    # ── Bootstrap admin ───────────────────────────────────────────────────────
    bootstrap_admin_email: str = "admin@localhost"
    bootstrap_admin_password: str = "changeme"

    # ── Rate limiting ─────────────────────────────────────────────────────────
    rate_limit_rpm: int = 60

    # ── Health checks ─────────────────────────────────────────────────────────
    health_check_interval: int = 60  # seconds

    # ── AI recommender ────────────────────────────────────────────────────────
    ai_backend: Literal["mock", "openai"] = "mock"
    openai_api_key: str | None = None

    # ── OAuth2 providers (Phase 2) ────────────────────────────────────────────
    github_client_id: str | None = None
    github_client_secret: str | None = None
    google_client_id: str | None = None
    google_client_secret: str | None = None

    @field_validator("secret_key", "jwt_secret_key")
    @classmethod
    def warn_default_secrets(cls, v: str, info) -> str:
        if v.startswith("change-me"):
            import warnings
            warnings.warn(
                f"{info.field_name} is using the default insecure value. "
                "Set a proper secret in .env before deploying.",
                stacklevel=2,
            )
        return v


@lru_cache
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()
