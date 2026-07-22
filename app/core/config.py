"""
Centralized application settings.

We use pydantic-settings so that:
  1. Every config value is typed (catches typos/missing values at startup,
     not at 2am when an agent silently fails).
  2. Values are loaded from environment variables / a .env file, so secrets
     (API keys, DB passwords) never get hardcoded or committed to git.
  3. There's exactly one source of truth (`get_settings()`) instead of
     `os.environ.get(...)` scattered across the codebase.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # --- App metadata ---
    app_name: str = "Agentic Financial Research Platform"
    environment: str = "local"  # local | docker | production

    # --- Anthropic API ---
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-5-20250929"

    # --- External data sources ---
    finnhub_api_key: str = ""
    sec_edgar_user_agent: str = "Agentic Financial Research Platform (you@example.com)"

    # --- Database ---
    # Async SQLAlchemy needs the `+asyncpg` driver suffix, not plain `postgresql://`.
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/finresearch"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """
    Cached so we parse the .env file once per process, not on every request.
    `lru_cache` with no arguments effectively makes this a lazy singleton.
    """
    return Settings()
