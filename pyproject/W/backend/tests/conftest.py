"""Shared fixtures for API tests."""

import pytest
from fastapi.testclient import TestClient
from uuid import UUID

from app.auth import VerifiedUser, get_verified_user
from app.config import get_settings
from app.main import app
from app.storage import MemoryFeedbackRepository


@pytest.fixture
def client(monkeypatch):
    """Create an isolated API client with a deterministic authenticated user."""
    repository = MemoryFeedbackRepository()
    monkeypatch.setattr("app.main.feedback_repository", repository)
    monkeypatch.setattr("app.main.settings", get_settings())
    previous_override = app.dependency_overrides.get(get_verified_user)
    test_user = VerifiedUser(
        user_id=UUID("11111111-1111-4111-8111-111111111111"),
        access_token="test-user-jwt",
    )
    app.dependency_overrides[get_verified_user] = lambda: test_user
    with TestClient(app) as test_client:
        try:
            yield test_client
        finally:
            if previous_override is None:
                app.dependency_overrides.pop(get_verified_user, None)
            else:
                app.dependency_overrides[get_verified_user] = previous_override
