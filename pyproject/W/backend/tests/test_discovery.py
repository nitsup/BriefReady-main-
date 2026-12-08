"""Tests for discovery-state provenance and AI-provider behavior."""

import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import adaption
import pytest

from app.schemas import (
    ConversationDetail,
    ConversationMessage,
    ConversationRecord,
    DiscoveryState,
    ProjectRecord,
)
from app.services.ai_discovery import AIDiscoveryTurn
from app.services.ai_provider import (
    AIProviderError,
    AIProviderUpstreamError,
    AdaptionAIProvider,
    MockAIProvider,
)
from app.services.discovery import build_discovery_update

_NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)
_USER_MESSAGE_ID = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")


def _project() -> ProjectRecord:
    return ProjectRecord(
        id=UUID("11111111-1111-4111-8111-111111111111"),
        owner_id=UUID("22222222-2222-4222-8222-222222222222"),
        title="Project",
        description="",
        status="draft",
        created_at=_NOW,
        updated_at=_NOW,
    )


def _message(role: str, content: str, position: int = 1) -> ConversationMessage:
    return ConversationMessage(
        id=_USER_MESSAGE_ID if role == "user" else uuid4(),
        conversation_id=UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"),
        position=position,
        role=role,
        content=content,
        client_request_id=UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc"),
        state_version=1,
        created_at=_NOW,
    )


def test_discovery_state_verifies_source_quotes_and_keeps_suggestions_pending():
    current_message = _message("user", "Build a website for local artists.")
    draft = AIDiscoveryTurn.model_validate(
        {
            "response": "Thanks, I have the core goal.",
            "next_question": "Who is the primary audience?",
            "confirmed": [
                {
                    "detail": "Build a website.",
                    "quote": "Build a website",
                }
            ],
            "unresolved_questions": ["Who is the primary audience?"],
            "assumptions": [
                {
                    "statement": "The project may need a gallery.",
                    "rationale": "Artist portfolios often include visual work.",
                    "evidence_quotes": ["not present in user text"],
                }
            ],
            "conflicts": [
                {
                    "description": "Two statements conflict.",
                    "evidence_quotes": ["Build a website", "for local artists."],
                }
            ],
            "suggestions": [
                {
                    "statement": "Consider an artist portfolio gallery.",
                    "rationale": "It could help visitors review work.",
                }
            ],
        }
    )

    assistant_content, state = build_discovery_update(
        DiscoveryState(version=0),
        draft,
        [],
        _project(),
        current_message.id,
        current_message.content,
        1,
    )

    assert assistant_content == (
        "Thanks, I have the core goal.\n\nWho is the primary audience?"
    )
    assert state.version == 1
    assert state.confirmed[0].confirmation == "user_stated"
    assert state.confirmed[0].evidence[0].message_id == current_message.id
    assert state.confirmed[0].evidence[0].quote == "Build a website"
    assert state.assumptions[0].evidence == []
    assert state.conflicts[0].evidence[0].quote == "Build a website"
    assert state.suggestions[0].status == "pending"


def test_discovery_state_rejects_unverified_confirmed_quotes():
    draft = AIDiscoveryTurn(
        response="I have noted that.",
        confirmed=[{"detail": "Invented", "quote": "not provided"}],
    )

    with pytest.raises(AIProviderUpstreamError, match="source quote"):
        build_discovery_update(
            DiscoveryState(version=0),
            draft,
            [],
            _project(),
            uuid4(),
            "Please build a simple site.",
            1,
        )


def test_project_description_quotes_keep_their_own_source_reference():
    project = _project().model_copy(
        update={"description": "Use a neutral color palette."}
    )
    draft = AIDiscoveryTurn(
        response="I have noted the visual direction.",
        confirmed=[
            {
                "detail": "Use a neutral color palette.",
                "quote": "Use a neutral color palette.",
            }
        ],
    )

    _, state = build_discovery_update(
        DiscoveryState(version=0),
        draft,
        [],
        project,
        uuid4(),
        "I would like to add more detail.",
        1,
    )

    evidence = state.confirmed[0].evidence[0]
    assert evidence.source == "project_description"
    assert evidence.project_id == project.id
    assert evidence.message_id is None


def test_mock_provider_never_fabricates_a_discovery_reply():
    provider = MockAIProvider()
    project = ProjectRecord(
        id=uuid4(),
        owner_id=uuid4(),
        title="Project",
        description="",
        status="draft",
        created_at=_NOW,
        updated_at=_NOW,
    )
    conversation = ConversationRecord(
        id=uuid4(),
        project_id=project.id,
        title="Discovery",
        status="active",
        version=0,
        state=DiscoveryState(version=0),
        created_at=_NOW,
        updated_at=_NOW,
    )
    detail = ConversationDetail(conversation=conversation, messages=[])

    with pytest.raises(AIProviderError, match="live AI provider"):
        asyncio.run(provider.continue_discovery(project, detail, uuid4(), "Hello"))


def test_adaption_provider_uses_saved_context_and_validates_discovery_json(monkeypatch):
    output = {
        "response": "Thanks, I understand the project goal.",
        "next_question": "Which users should it serve?",
        "confirmed": [
            {"detail": "Build a site.", "quote": "Build a site."},
        ],
        "unresolved_questions": ["Which users should it serve?"],
        "assumptions": [],
        "conflicts": [],
        "suggestions": [
            {
                "statement": "Consider a mobile-first layout.",
                "rationale": "Many visitors may use phones.",
            }
        ],
    }
    client = SimpleNamespace()
    captured = {}

    class FakeResponses:
        async def create(self, **params):
            captured.update(params)
            return SimpleNamespace(status="completed", output_text=json.dumps(output))

    client.responses = FakeResponses()

    class FakeClient:
        async def __aenter__(self):
            return client

        async def __aexit__(self, exc_type, exc, traceback):
            return None

    monkeypatch.setattr(adaption, "AsyncAdaption", lambda **kwargs: FakeClient())
    provider = AdaptionAIProvider("test-key", "test-model", 12)
    project = ProjectRecord(
        id=uuid4(),
        owner_id=uuid4(),
        title="Artists website",
        description="Build a site.",
        status="draft",
        created_at=_NOW,
        updated_at=_NOW,
    )
    conversation = ConversationRecord(
        id=uuid4(),
        project_id=project.id,
        title="Discovery",
        status="active",
        version=0,
        state=DiscoveryState(version=0),
        created_at=_NOW,
        updated_at=_NOW,
    )

    result = asyncio.run(
        provider.continue_discovery(
            project,
            ConversationDetail(conversation=conversation, messages=[]),
            uuid4(),
            "Build a site.",
        )
    )

    assert result.next_question == "Which users should it serve?"
    assert result.suggestions[0].statement == "Consider a mobile-first layout."
    assert captured["model"] == "test-model"
    assert captured["store"] is False
    request = json.loads(captured["input"])
    assert request["project"]["title"] == "Artists website"
    assert request["conversation"][0]["content"] == "Build a site."
    assert "next_question" in captured["instructions"]


def test_adaption_provider_rejects_invalid_discovery_response(monkeypatch):
    class FakeResponses:
        async def create(self, **params):
            return SimpleNamespace(
                status="completed",
                output_text='{"response": "Hi", "unexpected": true}',
            )

    class FakeClient:
        responses = FakeResponses()

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

    monkeypatch.setattr(adaption, "AsyncAdaption", lambda **kwargs: FakeClient())
    provider = AdaptionAIProvider("test-key", "test-model", 12)
    project = ProjectRecord(
        id=uuid4(),
        owner_id=uuid4(),
        title="Project",
        description="",
        status="draft",
        created_at=_NOW,
        updated_at=_NOW,
    )
    conversation = ConversationRecord(
        id=uuid4(),
        project_id=project.id,
        title="Discovery",
        status="active",
        version=0,
        state=DiscoveryState(version=0),
        created_at=_NOW,
        updated_at=_NOW,
    )

    with pytest.raises(AIProviderUpstreamError, match="invalid discovery output"):
        asyncio.run(
            provider.continue_discovery(
                project,
                ConversationDetail(conversation=conversation, messages=[]),
                uuid4(),
                "Hello",
            )
        )
