"""Shared Claude client."""

from functools import lru_cache

import anthropic

from app.config import get_settings


@lru_cache
def get_claude() -> anthropic.Anthropic | None:
    """Return a Claude client, or None when no API key is configured."""
    key = get_settings().anthropic_api_key
    if not key:
        return None
    return anthropic.Anthropic(api_key=key)
