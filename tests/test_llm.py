"""The Gemini helpers, with a fake client (no network)."""

from types import SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel

from app import llm
from app.config import get_settings


class Out(BaseModel):
    skills: list[str]


class FakeModels:
    def __init__(self, response=None, exc=None):
        self.response, self.exc, self.calls = response, exc, []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return self.response


@pytest.fixture
def fake(monkeypatch):
    def install(response=None, exc=None):
        models = FakeModels(response, exc)
        monkeypatch.setattr(llm, "get_gemini", lambda: SimpleNamespace(models=models))
        return models
    return install


def test_no_key_means_no_client(monkeypatch):
    monkeypatch.setattr(get_settings(), "gemini_api_key", None)
    llm.get_gemini.cache_clear()
    assert llm.get_gemini() is None
    assert llm.llm_structured("s", "p", Out) is None and llm.llm_text("s", "p") is None


def test_client_created_with_key(monkeypatch):
    monkeypatch.setattr(get_settings(), "gemini_api_key", "test-key")
    llm.get_gemini.cache_clear()
    try:
        assert llm.get_gemini() is not None
    finally:
        llm.get_gemini.cache_clear()


def test_structured_uses_json_schema_and_default_free_model(fake):
    models = fake(SimpleNamespace(parsed=Out(skills=["Python"]), text='{"skills":["Python"]}'))
    assert llm.llm_structured("sys", "prompt", Out) == Out(skills=["Python"])
    call = models.calls[0]
    assert call["model"] == "gemini-3.8-flash" and call["contents"] == "prompt"
    cfg = call["config"]
    assert cfg.system_instruction == "sys" and cfg.response_mime_type == "application/json"
    assert cfg.response_schema is Out


@pytest.mark.parametrize("response,expected", [
    (SimpleNamespace(parsed={"skills": ["Go"]}, text=None), Out(skills=["Go"])),
    (SimpleNamespace(parsed=None, text='{"skills": ["SQL"]}'), Out(skills=["SQL"])),
    (SimpleNamespace(parsed=None, text=None), None),
    (SimpleNamespace(parsed=None, text="not json"), None),
])
def test_structured_parsing_paths(fake, response, expected):
    fake(response)
    assert llm.llm_structured("s", "p", Out) == expected


def test_errors_fall_back_to_none(fake):
    fake(exc=httpx.ConnectError("offline"))
    assert llm.llm_structured("s", "p", Out) is None
    fake(exc=llm.errors.APIError(429, {"error": {"message": "quota"}}))
    assert llm.llm_text("s", "p") is None


def test_text(fake):
    models = fake(SimpleNamespace(text="  hello  "))
    assert llm.llm_text("sys", "p") == "hello"
    assert models.calls[0]["config"].system_instruction == "sys"
    fake(SimpleNamespace(text=""))
    assert llm.llm_text("s", "p") is None
