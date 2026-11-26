"""Shared Gemini client and small helpers that degrade gracefully.

Every helper returns None when no GEMINI_API_KEY is configured or the call
fails, so callers fall back to deterministic logic. The default model has a
free tier on the Gemini Developer API (set GEMINI_MODEL in .env to change it).
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import TypeVar

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from app.config import get_settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)
LLM_ERRORS = (errors.APIError, httpx.HTTPError, ValidationError, ValueError)


@lru_cache
def get_gemini() -> genai.Client | None:
    """Return a Gemini client, or None when no API key is configured."""
    key = get_settings().gemini_api_key
    if not key:
        return None
    return genai.Client(api_key=key)


def llm_structured(system: str, prompt: str, schema: type[T], max_tokens: int = 8000) -> T | None:
    """Ask Gemini for JSON matching `schema`; None if unavailable or invalid."""
    client = get_gemini()
    if client is None:
        return None
    try:
        resp = client.models.generate_content(
            model=get_settings().gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_schema=schema,
                max_output_tokens=max_tokens,
            ),
        )
        parsed = resp.parsed
        if isinstance(parsed, schema):
            return parsed
        if parsed is not None:
            return schema.model_validate(parsed)
        return schema.model_validate_json(resp.text) if resp.text else None
    except LLM_ERRORS as e:
        log.warning("Gemini structured call failed: %s", e)
        return None


def llm_text(system: str, prompt: str, max_tokens: int = 8000) -> str | None:
    client = get_gemini()
    if client is None:
        return None
    try:
        resp = client.models.generate_content(
            model=get_settings().gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(system_instruction=system,
                                               max_output_tokens=max_tokens),
        )
        text = (resp.text or "").strip()
    except LLM_ERRORS as e:
        log.warning("Gemini text call failed: %s", e)
        return None
    return text or None
