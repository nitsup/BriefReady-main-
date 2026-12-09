"""Authenticated plan generation contract and idempotency tests."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.auth import VerifiedUser, get_verified_user
from app.main import app, get_supabase_repository
from app.schemas import (
    ConversationDetail,
    ConversationRecord,
    DiscoveryState,
    PlanRecord,
    ProjectRecord,
)
from app.services.ai_plan import AIPlanDraft

_USER_ID = UUID("11111111-1111-4111-8111-111111111111")
_PROJECT_ID = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
_CONVERSATION_ID = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
_NOW = datetime(2026, 12, 9, tzinfo=timezone.utc)


def _plan_draft() -> AIPlanDraft:
    return AIPlanDraft.model_validate(
        {
            "status": "ready_for_review",
            "domain": "website_development",
            "output_format": "website_roadmap",
            "title": "Artist portfolio roadmap",
            "objective": "Help local artists present their work.",
            "recommendation": "Start with a focused portfolio site.",
            "rationale": "It directly supports the stated goal.",
            "relevant_alternatives": ["Use a hosted portfolio service."],
            "resources": ["Artist-provided images."],
            "tradeoffs": ["A custom build needs ongoing maintenance."],
            "risks": ["The initial image collection may be incomplete."],
            "dependencies": ["Artists must provide approved portfolio images."],
            "assumptions": [],
            "success_criteria": ["Visitors can view each artist's work."],
            "dynamic_sections": [
                {
                    "key": "content",
                    "title": "Portfolio content",
                    "content": "Organize images by artist and collection.",
                }
            ],
            "milestones": [
                {
                    "title": "Define the portfolio",
                    "description": "Agree on content and navigation.",
                    "acceptance_criteria": ["Artists approve the content structure."],
                },
                {
                    "title": "Build and review",
                    "description": "Implement the agreed portfolio.",
                    "acceptance_criteria": ["The site works on mobile and desktop."],
                },
            ],
            "tasks": [
                {
                    "title": "Collect artist portfolios",
                    "description": "Gather approved images and captions.",
                    "milestone_position": 1,
                    "acceptance_criteria": ["Each included image has an artist approval."],
                    "evidence_quotes": ["for local artists"],
                },
                {
                    "title": "Review responsive pages",
                    "description": "Check the site on phone and desktop sizes.",
                    "milestone_position": 2,
                    "acceptance_criteria": ["Navigation and images remain usable."],
                    "effort": "Estimate after the content inventory.",
                    "evidence_quotes": [],
                },
            ],
        }
    )


class FakePlanRepository:
    def __init__(self):
        project = ProjectRecord(
            id=_PROJECT_ID,
            owner_id=_USER_ID,
            title="Artist portfolio",
            description="Build a site for local artists.",
            status="active",
            project_type="website_development",
            created_at=_NOW,
            updated_at=_NOW,
        )
        conversation = ConversationRecord(
            id=_CONVERSATION_ID,
            project_id=_PROJECT_ID,
            title="Discovery",
            status="active",
            state=DiscoveryState(version=3, readiness="ready"),
            version=3,
            created_at=_NOW,
            updated_at=_NOW,
        )
        self.project = project
        self.detail = ConversationDetail(conversation=conversation, messages=[])
        self.plans: dict[UUID, PlanRecord] = {}
        self.created_count = 0

    async def get_project(self, token: str, project_id: UUID):
        return self.project if project_id == _PROJECT_ID else None

    async def get_conversation(
        self, token: str, project_id: UUID, conversation_id: UUID
    ):
        if project_id != _PROJECT_ID or conversation_id != _CONVERSATION_ID:
            return None
        return self.detail

    async def get_plan_by_request_id(
        self, token, project_id, conversation_id, client_request_id
    ):
        return next(
            (
                plan
                for plan in self.plans.values()
                if plan.project_id == project_id
                and plan.conversation_id == conversation_id
                and plan.client_request_id == client_request_id
            ),
            None,
        )

    async def create_plan_revision(self, token, project_id, payload, plan):
        saved = plan.model_copy(update={"revision": len(self.plans) + 1})
        self.plans[saved.id] = saved
        self.created_count += 1
        return saved


def _install_repository(repository: FakePlanRepository):
    app.dependency_overrides[get_supabase_repository] = lambda: repository
    app.dependency_overrides[get_verified_user] = lambda: VerifiedUser(
        user_id=_USER_ID,
        access_token="test-user-jwt",
    )


def test_plan_generation_returns_frontend_contract_and_correct_task_milestones(
    client, monkeypatch
):
    repository = FakePlanRepository()
    _install_repository(repository)
    calls = []

    class StubProvider:
        name = "test-provider"

        async def generate_plan(self, project, conversation, requested_format=None):
            calls.append((project.id, conversation.conversation.version, requested_format))
            return _plan_draft(), {
                "provider": "adaption",
                "model": "test-model",
                "request_id": "request-123",
                "usage": {"input_tokens": 10, "output_tokens": 20},
            }

    monkeypatch.setattr("app.main.get_ai_provider", lambda settings: StubProvider())
    response = client.post(
        f"/api/projects/{_PROJECT_ID}/plans",
        json={
            "conversation_id": str(_CONVERSATION_ID),
            "expected_conversation_version": 3,
            "client_request_id": str(uuid4()),
        },
    )
    try:
        assert response.status_code == 201
        plan = response.json()
        assert plan["format"] == "website_roadmap"
        assert "output_format" not in plan
        assert plan["sections"][0]["title"] == "Portfolio content"
        assert plan["elements"][0]["title"] == "Alternative"
        assert plan["milestones"][0]["tasks"][0]["title"] == "Collect artist portfolios"
        assert plan["milestones"][1]["tasks"][0]["estimate"] == (
            "Estimate after the content inventory."
        )
        assert plan["provider_metadata"]["usage"]["input_tokens"] == 10
        assert calls == [(_PROJECT_ID, 3, None)]
    finally:
        app.dependency_overrides.pop(get_supabase_repository, None)
        app.dependency_overrides.pop(get_verified_user, None)


def test_plan_generation_is_idempotent_before_stale_version_validation(
    client, monkeypatch
):
    repository = FakePlanRepository()
    request_id = uuid4()
    existing = PlanRecord(
        id=uuid4(),
        project_id=_PROJECT_ID,
        conversation_id=_CONVERSATION_ID,
        revision=1,
        client_request_id=request_id,
        status="ready_for_review",
        domain="website_development",
        output_format="website_roadmap",
        title="Existing plan",
        objective="Present artist work.",
        recommendation="Use a portfolio site.",
        rationale="It matches the goal.",
        conversation_version=3,
        created_at=_NOW,
    )
    repository.plans[existing.id] = existing
    repository.detail = ConversationDetail(
        conversation=repository.detail.conversation.model_copy(
            update={"version": 4, "state": DiscoveryState(version=4, readiness="ready")}
        ),
        messages=[],
    )
    _install_repository(repository)
    monkeypatch.setattr(
        "app.main.get_ai_provider",
        lambda settings: (_ for _ in ()).throw(AssertionError("provider must not run")),
    )

    response = client.post(
        f"/api/projects/{_PROJECT_ID}/plans",
        json={
            "conversation_id": str(_CONVERSATION_ID),
            "expected_conversation_version": 3,
            "client_request_id": str(request_id),
        },
    )
    try:
        assert response.status_code == 201
        assert response.json()["id"] == str(existing.id)
        assert repository.created_count == 0
    finally:
        app.dependency_overrides.pop(get_supabase_repository, None)
        app.dependency_overrides.pop(get_verified_user, None)
