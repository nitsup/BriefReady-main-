"""Health and readiness tests; external dependencies are mocked."""

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.config import Settings
from app.schemas import (
    ConversationDetail,
    ConversationRecord,
    DiscoveryState,
    ProjectRecord,
)
from app.services.ai_provider import AIProviderError, MockAIProvider
from app.storage import MemoryFeedbackRepository, create_feedback_repository
from app.supabase_storage import SupabaseUnavailable


def test_feedback_repository_factory_selects_memory_mode():
    repository = create_feedback_repository(Settings())

    assert isinstance(repository, MemoryFeedbackRepository)
    assert repository.backend == "memory"
    assert repository.check() is True


def test_feedback_repository_factory_selects_database_mode(monkeypatch):
    class FakePostgresRepository:
        backend = "postgresql"

        def __init__(self, database_url):
            self.database_url = database_url

    monkeypatch.setattr(
        "app.storage.PostgresFeedbackRepository",
        FakePostgresRepository,
    )
    repository = create_feedback_repository(
        Settings(database_url="postgresql://localhost/briefready_test")
    )

    assert isinstance(repository, FakePostgresRepository)
    assert repository.backend == "postgresql"


def test_health_reports_memory_feedback_and_mock_capabilities(client, monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    monkeypatch.setattr(
        "app.main.settings",
        Settings(ai_provider="mock"),
    )

    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["process_status"] == "healthy"
    assert body["database"] == "memory"
    assert body["feedback_storage"] == {
        "mode": "memory",
        "configured": False,
        "available": True,
        "status": "available",
    }
    assert body["project_storage"]["status"] == "not_configured"
    assert body["project_storage"]["schema_status"] == "not_checked"
    assert body["ai_provider"]["mode"] == "mock"
    assert body["ai_provider"]["configured"] is True
    assert body["ai_provider"]["conversations_supported"] is False
    assert body["ai_provider"]["plans_supported"] is False
    assert body["ai_provider"]["availability"] == "not_checked"


def test_e2_openapi_declares_route_error_responses(client):
    schema = client.get("/openapi.json").json()

    conversation_errors = schema["paths"][
        "/api/v2/projects/{project_id}/conversations"
    ]["post"]["responses"]
    assert {"401", "404", "409", "422", "503"} <= conversation_errors.keys()

    document_completion_errors = schema["paths"][
        "/api/v2/documents/{document_id}/complete"
    ]["post"]["responses"]
    assert {"401", "404", "422", "503"} <= document_completion_errors.keys()


def test_health_process_remains_healthy_when_feedback_database_is_unavailable(
    client,
    monkeypatch,
):
    class FailedPostgresRepository:
        backend = "postgresql"

        def check(self):
            return False

    monkeypatch.setattr("app.main.feedback_repository", FailedPostgresRepository())
    monkeypatch.setattr("app.main.settings", Settings(ai_provider="mock"))

    response = client.get("/health")
    body = response.json()

    assert response.status_code == 200
    assert body["status"] == "ok"
    assert body["process_status"] == "healthy"
    assert body["database"] == "unavailable"
    assert body["feedback_storage"]["mode"] == "postgresql"
    assert body["feedback_storage"]["available"] is False


def test_health_reports_available_database_feedback_mode(client, monkeypatch):
    class AvailablePostgresRepository:
        backend = "postgresql"

        def check(self):
            return True

    monkeypatch.setattr(
        "app.main.feedback_repository",
        AvailablePostgresRepository(),
    )
    monkeypatch.setattr("app.main.settings", Settings(ai_provider="mock"))

    body = client.get("/health").json()

    assert body["database"] == "postgresql"
    assert body["feedback_storage"]["mode"] == "postgresql"
    assert body["feedback_storage"]["configured"] is True
    assert body["feedback_storage"]["available"] is True
    assert body["feedback_storage"]["status"] == "available"


@pytest.mark.parametrize(
    ("api_key", "model", "configured"),
    [
        ("test-key", "test-model", True),
        (None, "test-model", False),
        ("test-key", None, False),
    ],
)
def test_health_reports_adaption_configuration_without_calling_provider(
    client,
    monkeypatch,
    api_key,
    model,
    configured,
):
    monkeypatch.setattr(
        "app.main.settings",
        Settings(
            ai_provider="adaption",
            adaption_api_key=api_key,
            adaption_model=model,
        ),
    )

    body = client.get("/health").json()

    assert body["ai_provider"]["selected"] == "adaption"
    assert body["ai_provider"]["mode"] == "live"
    assert body["ai_provider"]["configured"] is configured
    assert body["ai_provider"]["conversations_supported"] is configured
    assert body["ai_provider"]["plans_supported"] is configured
    assert body["ai_provider"]["availability"] == "not_checked"


def test_readiness_reports_missing_supabase_configuration(client, monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    monkeypatch.setattr("app.main.settings", Settings(ai_provider="mock"))

    response = client.get("/ready")
    body = response.json()

    assert response.status_code == 503
    assert body["status"] == "not_ready"
    assert body["scope"] == "supabase_storage_reachability"
    assert body["project_storage"]["configured"] is False
    assert body["project_storage"]["available"] is False
    assert body["project_storage"]["status"] == "not_configured"
    assert body["migrations"] == "not_checked"
    assert "supabase_auth_jwks" in body["unverified_checks"]


def test_readiness_supabase_failure_does_not_change_process_health(
    client,
    monkeypatch,
):
    class FailedRepository:
        def __init__(self, settings):
            pass

        async def check_connectivity(self):
            raise SupabaseUnavailable("Supabase project storage is unavailable.")

    monkeypatch.setattr(
        "app.main.settings",
        Settings(
            ai_provider="mock",
            supabase_url="https://briefready-test.supabase.co",
            supabase_anon_key="public-anon-key",
        ),
    )
    monkeypatch.setattr("app.main.SupabaseRepository", FailedRepository)

    health_response = client.get("/health")
    readiness_response = client.get("/ready")

    assert health_response.status_code == 200
    assert health_response.json()["process_status"] == "healthy"
    assert readiness_response.status_code == 503
    assert readiness_response.json()["status"] == "not_ready"
    assert readiness_response.json()["scope"] == "supabase_storage_reachability"
    assert readiness_response.json()["project_storage"]["status"] == "unavailable"


def test_readiness_reports_successful_storage_reachability(client, monkeypatch):
    class AvailableRepository:
        def __init__(self, settings):
            pass

        async def check_connectivity(self):
            return None

    monkeypatch.setattr(
        "app.main.settings",
        Settings(
            ai_provider="mock",
            supabase_url="https://briefready-test.supabase.co",
            supabase_anon_key="public-anon-key",
        ),
    )
    monkeypatch.setattr("app.main.SupabaseRepository", AvailableRepository)

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert response.json()["scope"] == "supabase_storage_reachability"
    assert response.json()["project_storage"]["available"] is True
    assert response.json()["project_storage"]["schema_status"] == "not_checked"
    assert response.json()["migrations"] == "not_checked"
    assert set(response.json()["unverified_checks"]) == {
        "database_migrations",
        "required_tables",
        "required_rpcs",
        "rls_policies",
        "supabase_auth_jwks",
        "live_ai_provider",
    }


def test_feedback_storage_failure_does_not_block_supabase_readiness(
    client,
    monkeypatch,
):
    class FailedFeedbackRepository:
        backend = "postgresql"

        def check(self):
            return False

    class AvailableSupabaseRepository:
        def __init__(self, settings):
            pass

        async def check_connectivity(self):
            return None

    monkeypatch.setattr("app.main.feedback_repository", FailedFeedbackRepository())
    monkeypatch.setattr(
        "app.main.settings",
        Settings(
            ai_provider="mock",
            supabase_url="https://briefready-test.supabase.co",
            supabase_anon_key="public-anon-key",
        ),
    )
    monkeypatch.setattr("app.main.SupabaseRepository", AvailableSupabaseRepository)

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert response.json()["scope"] == "supabase_storage_reachability"
    assert "feedback_storage" not in response.json()


def test_readiness_does_not_invoke_ai_provider(client, monkeypatch):
    class AvailableSupabaseRepository:
        def __init__(self, settings):
            pass

        async def check_connectivity(self):
            return None

    def fail_if_provider_is_selected(*args, **kwargs):
        pytest.fail("Readiness must not inspect or call the AI provider.")

    monkeypatch.setattr(
        "app.main.settings",
        Settings(
            ai_provider="adaption",
            adaption_api_key="test-key",
            adaption_model="test-model",
            supabase_url="https://briefready-test.supabase.co",
            supabase_anon_key="public-anon-key",
        ),
    )
    monkeypatch.setattr("app.main.SupabaseRepository", AvailableSupabaseRepository)
    monkeypatch.setattr("app.main.get_ai_provider", fail_if_provider_is_selected)

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_mock_provider_rejects_plan_generation():
    now = datetime.now(timezone.utc)
    project = ProjectRecord(
        id=uuid4(),
        owner_id=uuid4(),
        title="Project",
        description="",
        status="draft",
        created_at=now,
        updated_at=now,
    )
    conversation = ConversationRecord(
        id=uuid4(),
        project_id=project.id,
        title="Conversation",
        status="active",
        version=0,
        state=DiscoveryState(version=0),
        created_at=now,
        updated_at=now,
    )
    detail = ConversationDetail(conversation=conversation, messages=[])

    with pytest.raises(AIProviderError, match="Project plans require a configured live"):
        asyncio.run(MockAIProvider().generate_plan(project, detail))


def test_readiness_times_out_a_slow_supabase_check(client, monkeypatch):
    class SlowRepository:
        def __init__(self, settings):
            pass

        async def check_connectivity(self):
            await asyncio.sleep(0.1)

    monkeypatch.setattr("app.main.HEALTH_CHECK_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(
        "app.main.settings",
        Settings(
            ai_provider="mock",
            supabase_url="https://briefready-test.supabase.co",
            supabase_anon_key="public-anon-key",
        ),
    )
    monkeypatch.setattr("app.main.SupabaseRepository", SlowRepository)

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["project_storage"]["status"] == "unavailable"
