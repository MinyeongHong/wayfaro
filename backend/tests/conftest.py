"""Shared isolated PostgreSQL sessions; never use the development database."""
import os
import uuid
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from app.db.base import Base
from app.models import core  # noqa: F401


@pytest.fixture
def sessions():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a dedicated TEST_DATABASE_URL PostgreSQL database")
    admin = create_engine(url)
    schema = "wayfaro_cv_test_" + uuid.uuid4().hex
    with admin.begin() as db:
        db.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()
        with admin.begin() as db:
            db.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def private_client(sessions, monkeypatch):
    from fastapi.testclient import TestClient
    from pydantic import SecretStr
    from app.api.dependencies import get_db
    from app.config import settings
    from app.main import app
    # Existing integration fixtures explicitly consent to Gemini.
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("mock-key"))
    monkeypatch.setattr(settings, "gemini_model", "mock-model")
    monkeypatch.setattr(settings, "cv_match_cookie_secure", False)
    monkeypatch.setattr(settings, "request_limit_secret", SecretStr("test-request-secret-32-characters-minimum"))
    def override():
        with sessions() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()

