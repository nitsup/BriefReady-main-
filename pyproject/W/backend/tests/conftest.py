"""Shared fixtures for API tests."""

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.storage import MemoryFeedbackRepository


@pytest.fixture
def client(monkeypatch):
    """Create an isolated test client with a clean in-memory feedback store."""
    repository = MemoryFeedbackRepository()
    monkeypatch.setattr("app.main.feedback_repository", repository)
    monkeypatch.setattr("app.main.settings", get_settings())
    with TestClient(app) as test_client:
        yield test_client
