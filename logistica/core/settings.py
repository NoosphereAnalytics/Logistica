"""
Production-ready, typed configuration using pydantic-settings.

Sources (precedence):
- Defaults in code
- Profile file: config/<APP_ENV>.env or .env.dev (optional)
- OS environment variables

Usage: from logistica.core.settings import settings
"""

from __future__ import annotations

import datetime
import os
from typing import Optional

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Default to .env.dev; tests and get_settings() can override via _env_file
    model_config = SettingsConfigDict(
        env_file=(".env.dev",),
        case_sensitive=False,
        extra="ignore",
    )

    # Environment/profile
    app_env: str = Field(default="dev", description="Environment profile: dev|test|prod")
    log_level: str = Field(default="INFO")
    verbose: bool = Field(default=False)
    user_agent: str = Field(
        default="logistica-cli/0.1",
        description="Default HTTP user agent for outgoing download requests.",
    )

    # Database
    database_url: Optional[str] = None
    db_driver: str = Field(default="sqlite", description="sqlite|postgresql+psycopg")
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "logistica"
    db_user: Optional[str] = None
    db_password: Optional[str] = None

    # Settings loading config
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        if self.db_driver.startswith("sqlite"):
            return "sqlite:///data/logistica.db"
        pw = f":{self.db_password}" if self.db_password else ""
        usr = f"{self.db_user}{pw}@" if self.db_user else ""
        return f"{self.db_driver}://{usr}{self.db_host}:{self.db_port}/{self.db_name}"

def get_settings() -> Settings:
    """Construct Settings with environment-profile files applied.

    Precedence: config/<APP_ENV>.env (if exists) -> .env.dev -> OS env.
    APP_ENV defaults to 'dev'. Uses python-dotenv under the hood via pydantic-settings.
    """
    env = os.getenv("APP_ENV", "dev")
    _env_file = f"config/{env}.env"
    return Settings(_env_file=_env_file)


# Singleton settings instance for app importers
settings = get_settings()
