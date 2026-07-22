from functools import lru_cache

from anthropic import AsyncAnthropic

from app.core.config import get_settings


@lru_cache
def get_anthropic_client() -> AsyncAnthropic:
    """One shared async client per process, reusing its connection pool."""
    return AsyncAnthropic(api_key=get_settings().anthropic_api_key)
