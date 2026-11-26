"""Test fixtures.

By default tests use in-memory SQLite (no Docker needed). Set TEST_DATABASE_URL
to run the same suite against Postgres, e.g.
    TEST_DATABASE_URL=postgresql+psycopg://majhet:majhet@localhost:5433/majhet_test uv run pytest
"""

import os

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL")
os.environ["DATABASE_URL"] = TEST_DB_URL or "sqlite+pysqlite:///:memory:"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import close_all_sessions, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.config import get_settings
from app.db import Base, get_db, get_session_factory
from app.llm import get_claude
from app.services import discovery
from app.main import app


def _make_engine():
    if TEST_DB_URL:
        return create_engine(TEST_DB_URL)
    return create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "upload_dir", str(tmp_path / "uploads"))
    # Never call the real Claude API from tests; the rule-based planner is used.
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    get_claude.cache_clear()
    # Never hit real job boards from tests; tests that need jobs pass fake sources.
    monkeypatch.setattr(discovery, "get_sources", lambda: [])
    # Email can never leave a test run: dry-run only, into a temp outbox, no SMTP account.
    monkeypatch.setattr(get_settings(), "email_mode", "dry_run")
    monkeypatch.setattr(get_settings(), "outbox_dir", str(tmp_path / "outbox"))
    monkeypatch.setattr(get_settings(), "smtp_username", None)
    monkeypatch.setattr(get_settings(), "smtp_password", None)
    monkeypatch.setattr(get_settings(), "email_redirect_to", None)
    engine = _make_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    app.dependency_overrides[get_session_factory] = lambda: TestSession
    with TestClient(app) as c:
        c.session_factory = TestSession
        yield c
    app.dependency_overrides.clear()
    close_all_sessions()  # release locks held by sessions tests opened directly
    Base.metadata.drop_all(engine)
    engine.dispose()
