"""Shared Claude client and small helpers that degrade gracefully.

Every helper returns None when no API key is configured or the call fails, so
callers can fall back to deterministic logic.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import TypeVar

import anthropic
from pydantic import BaseModel

from app.config import get_settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


@lru_cache
def get_claude() -> anthropic.Anthropic | None:
    """Return a Claude client, or None when no API key is configured."""
    key = get_settings().anthropic_api_key
    if not key:
        return None
    return anthropic.Anthropic(api_key=key)


def claude_structured(system: str, prompt: str, schema: type[T], effort: str = "low",
                      max_tokens: int = 8000) -> T | None:
    client = get_claude()
    if client is None:
        return None
    try:
        resp = client.messages.parse(
            model=get_settings().claude_model,
            max_tokens=max_tokens,
            system=system,
            output_config={"effort": effort},
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
        )
    except anthropic.APIError as e:
        log.warning("Claude structured call failed: %s", e)
        return None
    if resp.stop_reason == "refusal":
        return None
    return resp.parsed_output


def claude_text(system: str, prompt: str, effort: str = "medium",
                max_tokens: int = 8000) -> str | None:
    client = get_claude()
    if client is None:
        return None
    try:
        resp = client.messages.create(
            model=get_settings().claude_model,
            max_tokens=max_tokens,
            system=system,
            output_config={"effort": effort},
            messages=[{"role": "user", "content": prompt}],
        )
    except anthropic.APIError as e:
        log.warning("Claude text call failed: %s", e)
        return None
    if resp.stop_reason in ("refusal", "max_tokens"):
        return None
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    return text or None
