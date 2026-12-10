"""Authenticated project conversation API tests."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest

from app.auth import VerifiedUser, get_verified_user
from app.main import app, get_supabase_repository
from app.schemas import (
    ConversationDetail,
    ConversationMessage,
    ConversationRecord,
    ConversationSummary,
    ConfirmedInformation,
    DiscoverySuggestion,
    DiscoveryState,
    ProjectRecord,
)
from app.services.ai_discovery import AIDiscoveryTurn
from app.services.ai_provider import AIProviderError
from app.supabase_storage import ConversationConflict, ConversationNotFound

_USER_A = UUID("11111111-1111-4111-8111-111111111111")
_USER_B = UUID("22222222-2222-4222-8222-222222222222")
_PROJECT_A = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
_PROJECT_B = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
_NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)


def _project(project_id: UUID, owner_id: UUID) -> ProjectRecord:
    return ProjectRecord(
        id=project_id,
        owner_id=owner_id,
        title="Project",
        description="A project description.",
        status="draft",
        created_at=_NOW,
        updated_at=_NOW,
    )


class FakeConversationRepository:
    """Test double enforcing project ownership and atomic conversation turns."""

    def __init__(self):
        self.projects = {
            _PROJECT_A: _project(_PROJECT_A, _USER_A),
            _PROJECT_B: _project(_PROJECT_B, _USER_B),
        }
        self.tokens = {
            "test-user-jwt": _USER_A,
            "user-a-jwt": _USER_A,
            "user-b-jwt": _USER_B,
        }
        self.conversations: dict[UUID, ConversationRecord] = {}
        self.messages: dict[UUID, list[ConversationMessage]] = {}

    def _visible_project(self, token: str, project_id: UUID) -> ProjectRecord | None:
        project = self.projects.get(project_id)
        if project is None or self.tokens.get(token) != project.owner_id:
            return None
        return project

    async def get_project(self, token: str, project_id: UUID):
        return self._visible_project(token, project_id)

    async def create_conversation(self, token, project_id, payload):
        if self._visible_project(token, project_id) is None:
            raise AssertionError("API must check project ownership before creating")
        record = ConversationRecord(
            id=uuid4(),
            project_id=project_id,
            title=payload.title,
            status="active",
            state=DiscoveryState(version=0),
            version=0,
            created_at=_NOW,
            updated_at=_NOW,
        )
        self.conversations[record.id] = record
        self.messages[record.id] = []
        return record

    async def list_conversations(self, token, project_id):
        if self._visible_project(token, project_id) is None:
            return []
        records = [
            record
            for record in self.conversations.values()
            if record.project_id == project_id
        ]
        return [
            ConversationSummary.model_validate(
                record.model_dump(exclude={"state"})
            )
            for record in records
        ]

    async def get_conversation(self, token, project_id, conversation_id):
        if self._visible_project(token, project_id) is None:
            return None
        record = self.conversations.get(conversation_id)
        if record is None or record.project_id != project_id:
            return None
        return ConversationDetail(
            conversation=record,
            messages=self.messages[conversation_id],
        )

    async def update_conversation(self, token, project_id, conversation_id, payload):
        detail = await self.get_conversation(token, project_id, conversation_id)
        if detail is None:
            return None
        updated = detail.conversation.model_copy(
            update=payload.model_dump(exclude_unset=True, exclude_none=True)
        )
        self.conversations[conversation_id] = updated
        return updated

    async def append_conversation_turn(
        self,
        token,
        project_id,
        conversation_id,
        client_request_id,
        expected_version,
        user_message_id,
        user_content,
        assistant_content,
        next_state,
        generated_title=None,
    ):
        detail = await self.get_conversation(token, project_id, conversation_id)
        if detail is None:
            raise AssertionError("The route must verify conversation ownership")
        if detail.conversation.version != expected_version:
            raise AssertionError("The route must reject stale versions")
        version = expected_version + 1
        user_message = ConversationMessage(
            id=user_message_id,
            conversation_id=conversation_id,
            position=len(detail.messages) + 1,
            role="user",
            content=user_content,
            client_request_id=client_request_id,
            state_version=version,
            created_at=_NOW,
        )
        assistant_message = ConversationMessage(
            id=uuid4(),
            conversation_id=conversation_id,
            position=len(detail.messages) + 2,
            role="assistant",
            content=assistant_content,
            client_request_id=client_request_id,
            state_version=version,
            created_at=_NOW,
        )
        updated = detail.conversation.model_copy(
            update={
                "state": next_state,
                "version": version,
                "updated_at": _NOW,
                "title": generated_title or detail.conversation.title,
            }
        )
        self.conversations[conversation_id] = updated
        self.messages[conversation_id].extend([user_message, assistant_message])
        return updated, user_message, assistant_message

    async def decide_conversation_suggestion(
        self,
        token,
        project_id,
        conversation_id,
        suggestion_id,
        status,
        expected_version,
    ):
        detail = await self.get_conversation(token, project_id, conversation_id)
        if detail is None:
            raise AssertionError("The route must verify conversation ownership")
        if detail.conversation.version != expected_version:
            raise AssertionError("The route must reject stale versions")
        suggestion = next(
            (
                item
                for item in detail.conversation.state.suggestions
                if item.id == suggestion_id
            ),
            None,
        )
        if suggestion is None:
            raise ConversationNotFound("Suggestion not found.")
        if suggestion.status == status:
            return detail.conversation
        if suggestion.status != "pending":
            raise ConversationConflict("The suggestion was already decided.")
        suggestions = [
            item.model_copy(update={"status": status})
            if item.id == suggestion_id
            else item
            for item in detail.conversation.state.suggestions
        ]
        confirmed = list(detail.conversation.state.confirmed)
        if status == "approved":
            confirmed.append(
                ConfirmedInformation(
                    detail=suggestion.statement,
                    confirmation="user_approved",
                    suggestion_id=suggestion.id,
                )
            )
            if suggestion.project_update is not None:
                project = self.projects[project_id]
                proposal = suggestion.project_update
                if project.model_dump(
                    include=set(proposal.based_on.model_dump().keys())
                ) != proposal.based_on.model_dump():
                    raise ConversationConflict("Project metadata changed after the proposal.")
                updates = proposal.model_dump(
                    exclude={"based_on"},
                    exclude_unset=True,
                )
                if updates.get("project_type") not in {None, "other"}:
                    updates["custom_project_type"] = None
                self.projects[project_id] = project.model_copy(update=updates)
        state = detail.conversation.state.model_copy(
            update={
                "version": expected_version + 1,
                "suggestions": suggestions,
                "confirmed": confirmed,
            }
        )
        updated = detail.conversation.model_copy(
            update={"state": state, "version": expected_version + 1}
        )
        self.conversations[conversation_id] = updated
        return updated


@pytest.fixture
def conversation_repository():
    repository = FakeConversationRepository()
    app.dependency_overrides[get_supabase_repository] = lambda: repository
    try:
        yield repository
    finally:
        app.dependency_overrides.pop(get_supabase_repository, None)


def _as_user(user_id: UUID, token: str):
    app.dependency_overrides[get_verified_user] = lambda: VerifiedUser(
        user_id=user_id,
        access_token=token,
    )


def test_conversations_create_list_retrieve_and_enforce_project_ownership(
    client,
    conversation_repository,
):
    first = client.post(
        f"/api/projects/{_PROJECT_A}/conversations",
        json={"title": "Discovery one"},
    )
    second = client.post(
        f"/api/projects/{_PROJECT_A}/conversations",
        json={"title": "Discovery two"},
    )

    assert first.status_code == 201
    assert second.status_code == 201
    conversation_id = first.json()["id"]
    listed = client.get(f"/api/projects/{_PROJECT_A}/conversations")
    restored = client.get(
        f"/api/projects/{_PROJECT_A}/conversations/{conversation_id}"
    )

    assert listed.status_code == 200
    assert {item["title"] for item in listed.json()} == {
        "Discovery one",
        "Discovery two",
    }
    assert restored.status_code == 200
    assert restored.json()["conversation"]["state"]["version"] == 0
    assert restored.json()["messages"] == []

    _as_user(_USER_B, "user-b-jwt")
    denied = client.get(
        f"/api/projects/{_PROJECT_A}/conversations/{conversation_id}"
    )
    assert denied.status_code == 404


def test_conversation_routes_require_a_verified_user(
    client,
    conversation_repository,
):
    app.dependency_overrides.pop(get_verified_user, None)
    try:
        response = client.get(
            f"/api/projects/{_PROJECT_A}/conversations"
        )
    finally:
        app.dependency_overrides[get_verified_user] = lambda: VerifiedUser(
            user_id=_USER_A,
            access_token="test-user-jwt",
        )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_message_turn_persists_state_and_duplicate_submission_is_idempotent(
    client,
    conversation_repository,
    monkeypatch,
):
    created = client.post(
        f"/api/projects/{_PROJECT_A}/conversations",
        json={"title": "Discovery"},
    ).json()
    conversation_id = created["id"]
    request_id = str(uuid4())
    provider_calls = []

    class StubAIProvider:
        async def continue_discovery(
            self,
            project,
            conversation,
            user_message_id,
            user_content,
        ):
            provider_calls.append(user_content)
            return AIDiscoveryTurn(
                response="Thanks, I understand the core request.",
                next_question="Who is the primary audience?",
                confirmed=[
                    {"detail": "Build a website.", "quote": "Build a website"}
                ],
                unresolved_questions=["Who is the primary audience?"],
                suggestions=[
                    {
                        "statement": "Consider an accessible color palette.",
                        "rationale": "It can improve readability.",
                    }
                ],
            )

    monkeypatch.setattr("app.main.get_ai_provider", lambda settings: StubAIProvider())
    payload = {
        "content": "Build a website for local artists.",
        "client_request_id": request_id,
        "expected_version": 0,
    }
    path = (
        f"/api/projects/{_PROJECT_A}/conversations/{conversation_id}/messages"
    )
    response = client.post(path, json=payload)

    assert response.status_code == 201
    turn = response.json()
    assert turn["user_message"]["position"] == 1
    assert turn["assistant_message"]["position"] == 2
    assert turn["assistant_message"]["content"].endswith(
        "Who is the primary audience?"
    )
    assert turn["conversation"]["version"] == 1
    assert turn["conversation"]["state"]["confirmed"][0]["evidence"][0][
        "message_id"
    ] == turn["user_message"]["id"]
    assert turn["conversation"]["state"]["suggestions"][0]["status"] == "pending"

    repeated = client.post(path, json=payload)
    restored = client.get(
        f"/api/projects/{_PROJECT_A}/conversations/{conversation_id}"
    )
    assert repeated.status_code == 201
    assert repeated.json()["assistant_message"]["id"] == turn["assistant_message"]["id"]
    assert len(restored.json()["messages"]) == 2
    assert provider_calls == ["Build a website for local artists."]


def test_ai_generated_title_is_stored_in_the_atomic_turn(
    client,
    conversation_repository,
    monkeypatch,
):
    created = client.post(
        f"/api/projects/{_PROJECT_A}/conversations",
        json={},
    ).json()

    class TitledProvider:
        async def continue_discovery(
            self, project, conversation, user_message_id, user_content
        ):
            return AIDiscoveryTurn(
                response="I understand the study goal.",
                conversation_title="JEE Study Platform",
                understanding={"primary_domain": "academic_study"},
            )

    monkeypatch.setattr("app.main.get_ai_provider", lambda settings: TitledProvider())
    response = client.post(
        f"/api/projects/{_PROJECT_A}/conversations/{created['id']}/messages",
        json={
            "content": "Build a platform for JEE students.",
            "client_request_id": str(uuid4()),
            "expected_version": 0,
        },
    )

    assert response.status_code == 201
    assert response.json()["conversation"]["title"] == "JEE Study Platform"
    restored = client.get(
        f"/api/projects/{_PROJECT_A}/conversations/{created['id']}"
    )
    assert restored.json()["conversation"]["title"] == "JEE Study Platform"


def test_project_metadata_proposal_requires_approval_and_rejects_stale_baseline(
    client,
    conversation_repository,
):
    created = client.post(
        f"/api/projects/{_PROJECT_A}/conversations",
        json={},
    ).json()
    conversation_id = UUID(created["id"])
    project = conversation_repository.projects[_PROJECT_A]
    suggestion = DiscoverySuggestion(
        id=uuid4(),
        statement="Use the academic study category.",
        rationale="The stated goal is exam preparation.",
        project_update={
            "project_type": "academic_study",
            "based_on": {
                "title": project.title,
                "description": project.description,
                "project_type": project.project_type,
                "custom_project_type": project.custom_project_type,
            },
        },
    )
    current = conversation_repository.conversations[conversation_id]
    conversation_repository.conversations[conversation_id] = current.model_copy(
        update={"state": DiscoveryState(version=0, suggestions=[suggestion])}
    )

    pending = client.get(
        f"/api/projects/{_PROJECT_A}/conversations/{conversation_id}"
    ).json()["conversation"]["state"]["suggestions"][0]
    assert pending["status"] == "pending"
    assert conversation_repository.projects[_PROJECT_A].project_type == "other"

    conversation_repository.projects[_PROJECT_A] = project.model_copy(
        update={"title": "User's corrected title"}
    )
    response = client.patch(
        f"/api/projects/{_PROJECT_A}/conversations/{conversation_id}"
        f"/suggestions/{suggestion.id}",
        json={"status": "approved", "expected_version": 0},
    )

    assert response.status_code == 409
    assert conversation_repository.projects[_PROJECT_A].project_type == "other"
    assert conversation_repository.projects[_PROJECT_A].title == "User's corrected title"


def test_stale_message_and_provider_failure_do_not_persist_a_turn(
    client,
    conversation_repository,
    monkeypatch,
):
    created = client.post(
        f"/api/projects/{_PROJECT_A}/conversations",
        json={},
    ).json()
    conversation_id = created["id"]
    path = (
        f"/api/projects/{_PROJECT_A}/conversations/{conversation_id}/messages"
    )

    class FailingProvider:
        async def continue_discovery(
            self,
            project,
            conversation,
            user_message_id,
            user_content,
        ):
            raise AIProviderError("The AI provider is unavailable.")

    monkeypatch.setattr("app.main.get_ai_provider", lambda settings: FailingProvider())
    failed = client.post(
        path,
        json={
            "content": "A message that should not be stored yet.",
            "client_request_id": str(uuid4()),
            "expected_version": 0,
        },
    )
    stale = client.post(
        path,
        json={
            "content": "Stale request.",
            "client_request_id": str(uuid4()),
            "expected_version": 2,
        },
    )

    assert failed.status_code == 503
    assert stale.status_code == 409
    assert conversation_repository.messages[UUID(conversation_id)] == []


def test_conversation_can_be_renamed_and_archived(client, conversation_repository):
    created = client.post(
        f"/api/projects/{_PROJECT_A}/conversations",
        json={},
    ).json()
    path = f"/api/projects/{_PROJECT_A}/conversations/{created['id']}"

    renamed = client.patch(path, json={"title": "Planning context"})
    archived = client.patch(path, json={"status": "archived"})

    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Planning context"
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    rejected = client.post(
        f"{path}/messages",
        json={
            "content": "This should not be sent.",
            "client_request_id": str(uuid4()),
            "expected_version": 0,
        },
    )
    assert rejected.status_code == 409


def test_suggestion_is_pending_until_explicit_user_approval(
    client,
    conversation_repository,
):
    created = client.post(
        f"/api/projects/{_PROJECT_A}/conversations",
        json={},
    ).json()
    conversation_id = UUID(created["id"])
    suggestion = DiscoverySuggestion(
        id=uuid4(),
        statement="Consider an accessible color palette.",
        rationale="It may improve readability.",
    )
    existing = conversation_repository.conversations[conversation_id]
    conversation_repository.conversations[conversation_id] = existing.model_copy(
        update={
            "state": DiscoveryState(version=0, suggestions=[suggestion]),
        }
    )

    before = client.get(
        f"/api/projects/{_PROJECT_A}/conversations/{conversation_id}"
    ).json()["conversation"]["state"]
    approved = client.patch(
        f"/api/projects/{_PROJECT_A}/conversations/{conversation_id}"
        f"/suggestions/{suggestion.id}",
        json={"status": "approved", "expected_version": 0},
    )

    assert before["suggestions"][0]["status"] == "pending"
    assert approved.status_code == 200
    result = approved.json()["state"]
    assert result["suggestions"][0]["status"] == "approved"
    assert result["confirmed"][0]["confirmation"] == "user_approved"
