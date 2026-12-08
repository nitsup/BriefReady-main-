"""Authenticated project and project-scoped analysis API tests."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth import VerifiedUser, get_verified_user
from app.main import app, get_supabase_repository
from app.schemas import (
    AnalysisRunRecord,
    AnalyzeResponse,
    DraftBrief,
    ProjectRecord,
)

_USER_A = UUID("11111111-1111-4111-8111-111111111111")
_USER_B = UUID("22222222-2222-4222-8222-222222222222")
_PROJECT_A = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
_PROJECT_B = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
_CREATED_AT = datetime(2026, 12, 8, tzinfo=timezone.utc)


def _project(project_id: UUID, owner_id: UUID) -> ProjectRecord:
    return ProjectRecord(
        id=project_id,
        owner_id=owner_id,
        title="Project",
        description="",
        status="draft",
        created_at=_CREATED_AT,
        updated_at=_CREATED_AT,
    )


class FakeSupabaseRepository:
    """Test double enforcing the same per-token owner visibility as RLS."""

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
        self.analysis_runs: dict[UUID, AnalysisRunRecord] = {}
        self.updated_ids: list[UUID] = []
        self.deleted_ids: list[UUID] = []
        self.created_analysis_project_ids: list[UUID] = []

    def _visible(self, token: str, project_id: UUID) -> ProjectRecord | None:
        project = self.projects.get(project_id)
        if project is None or self.tokens.get(token) != project.owner_id:
            return None
        return project

    async def create_project(self, token, payload):
        record = _project(uuid4(), self.tokens[token])
        record = record.model_copy(
            update={
                "title": payload.title,
                "description": payload.description,
                "status": payload.status,
            }
        )
        self.projects[record.id] = record
        return record

    async def list_projects(self, token):
        owner_id = self.tokens[token]
        return [project for project in self.projects.values() if project.owner_id == owner_id]

    async def get_project(self, token, project_id):
        return self._visible(token, project_id)

    async def update_project(self, token, project_id, payload):
        project = self._visible(token, project_id)
        if project is None:
            return None
        self.updated_ids.append(project_id)
        updated = project.model_copy(update=payload.model_dump(exclude_unset=True))
        self.projects[project_id] = updated
        return updated

    async def delete_project(self, token, project_id):
        if self._visible(token, project_id) is None:
            return False
        self.deleted_ids.append(project_id)
        del self.projects[project_id]
        return True

    async def create_analysis_run(self, token, project_id, request, result):
        if self._visible(token, project_id) is None:
            raise AssertionError("API must verify ownership before inserting an analysis run")
        record = AnalysisRunRecord(
            id=uuid4(),
            project_id=project_id,
            original_text=request.original_text,
            preset=request.preset,
            result=result,
            created_at=_CREATED_AT,
        )
        self.analysis_runs[record.id] = record
        self.created_analysis_project_ids.append(project_id)
        return record

    async def list_analysis_runs(self, token, project_id):
        if self._visible(token, project_id) is None:
            return []
        return [
            record
            for record in self.analysis_runs.values()
            if record.project_id == project_id
        ]

    async def get_analysis_run(self, token, project_id, run_id):
        record = self.analysis_runs.get(run_id)
        if record is None or record.project_id != project_id:
            return None
        return record if self._visible(token, project_id) is not None else None


@pytest.fixture
def repository():
    fake = FakeSupabaseRepository()
    app.dependency_overrides[get_supabase_repository] = lambda: fake
    try:
        yield fake
    finally:
        app.dependency_overrides.pop(get_supabase_repository, None)


def _as_user(user_id: UUID, token: str):
    app.dependency_overrides[get_verified_user] = lambda: VerifiedUser(
        user_id=user_id,
        access_token=token,
    )


def test_project_routes_require_authentication(client):
    app.dependency_overrides.pop(get_verified_user, None)
    try:
        response = client.get("/api/projects")
    finally:
        app.dependency_overrides[get_verified_user] = lambda: VerifiedUser(
            user_id=_USER_A,
            access_token="test-user-jwt",
        )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("path", ["/api/analyze", "/api/analyze/stream"])
def test_analysis_routes_require_authentication(client, path):
    app.dependency_overrides.pop(get_verified_user, None)
    try:
        response = client.post(
            path,
            json={"original_text": "Build a website.", "preset": "general"},
        )
    finally:
        app.dependency_overrides[get_verified_user] = lambda: VerifiedUser(
            user_id=_USER_A,
            access_token="test-user-jwt",
        )

    assert response.status_code == 401


def test_project_create_ignores_no_owner_field_and_rls_owner_is_returned(
    client,
    repository,
):
    response = client.post(
        "/api/projects",
        json={"title": "New project", "description": "Description"},
    )

    assert response.status_code == 201
    assert UUID(response.json()["owner_id"]) == _USER_A
    assert response.json()["title"] == "New project"


def test_spoofed_owner_id_is_rejected(client, repository):
    response = client.post(
        "/api/projects",
        json={"title": "Spoofed", "owner_id": str(_USER_B)},
    )

    assert response.status_code == 422
    assert response.json()["error"] == "validation_error"


def test_user_a_cannot_read_or_modify_user_b_project(client, repository):
    response = client.get(f"/api/projects/{_PROJECT_B}")
    assert response.status_code == 404

    updated = client.patch(
        f"/api/projects/{_PROJECT_B}",
        json={"title": "Takeover"},
    )
    assert updated.status_code == 404
    assert repository.updated_ids == []
    assert repository.projects[_PROJECT_B].title == "Project"


def test_user_b_can_only_list_their_own_projects(client, repository):
    _as_user(_USER_B, "user-b-jwt")
    response = client.get("/api/projects")

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [str(_PROJECT_B)]


def test_project_update_and_delete_are_owner_scoped(client, repository):
    updated = client.patch(
        f"/api/projects/{_PROJECT_A}",
        json={"title": "Updated"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Updated"

    deleted = client.delete(f"/api/projects/{_PROJECT_A}")
    assert deleted.status_code == 204
    assert _PROJECT_A in repository.deleted_ids


def test_analysis_is_saved_only_to_an_owned_project(client, repository, monkeypatch):
    result = AnalyzeResponse(
        original_text="Build a library website.",
        preset="general",
        confirmed=[],
        unclear=[],
        missing=[],
        draft_brief=DraftBrief(text="", email_text="", whatsapp_text=""),
        deliverables_checklist=[],
        client_questions=[],
    )

    async def fake_analyze(payload):
        return result, "deterministic_fallback"

    monkeypatch.setattr("app.main._analyze", fake_analyze)
    saved = client.post(
        f"/api/projects/{_PROJECT_A}/analysis-runs",
        json={"original_text": "Build a library website."},
    )
    assert saved.status_code == 201
    assert saved.json()["project_id"] == str(_PROJECT_A)
    assert repository.created_analysis_project_ids == [_PROJECT_A]

    _as_user(_USER_B, "user-b-jwt")
    monkeypatch.setattr(
        "app.main._analyze",
        lambda payload: pytest.fail("analysis must not run for an unowned project"),
    )
    denied = client.post(
        f"/api/projects/{_PROJECT_A}/analysis-runs",
        json={"original_text": "Build another project."},
    )
    assert denied.status_code == 404
    assert repository.created_analysis_project_ids == [_PROJECT_A]


def test_analysis_history_is_scoped_to_project_and_owner(client, repository):
    run = AnalysisRunRecord(
        id=uuid4(),
        project_id=_PROJECT_B,
        original_text="Build a website.",
        preset="general",
        result=AnalyzeResponse(
            original_text="Build a website.",
            preset="general",
            confirmed=[],
            unclear=[],
            missing=[],
            draft_brief=DraftBrief(text="", email_text="", whatsapp_text=""),
            deliverables_checklist=[],
            client_questions=[],
        ),
        created_at=_CREATED_AT,
    )
    repository.analysis_runs[run.id] = run

    denied = client.get(
        f"/api/projects/{_PROJECT_B}/analysis-runs/{run.id}",
    )
    assert denied.status_code == 404

    _as_user(_USER_B, "user-b-jwt")
    allowed = client.get(
        f"/api/projects/{_PROJECT_B}/analysis-runs/{run.id}",
    )
    assert allowed.status_code == 200
    assert allowed.json()["project_id"] == str(_PROJECT_B)
