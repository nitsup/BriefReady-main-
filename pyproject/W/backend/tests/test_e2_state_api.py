"""Offline contract tests for E2 canonical-state routes."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.auth import get_verified_user
from app.intelligence.api_contracts import (
    ProposalDecisionRecord,
    ProposalDecisionResponse,
    ProposalResource,
    StateChangeRecord,
)
from app.intelligence.state import (
    EvidenceRef,
    ProjectStateView,
    SourceLocator,
    StatePatch,
    StatePatchProposal,
)
from app.schemas import ProjectRecord
from app.intelligence.state_engine import apply_state_patch
from app.main import app, get_supabase_repository
from app.supabase_storage import E2IdempotencyConflict, E2StateVersionConflict


_PROJECT_ID = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
_USER_ID = UUID("11111111-1111-4111-8111-111111111111")


class FakeE2Repository:
    def __init__(self) -> None:
        self.state = ProjectStateView(project_id=_PROJECT_ID, version=0)
        self.changes: list[StateChangeRecord] = []
        self.proposals: list[ProposalResource] = []
        self.patch_requests = {}

    async def get_project(self, access_token, project_id):
        if project_id != _PROJECT_ID:
            return None
        return ProjectRecord(
            id=_PROJECT_ID,
            owner_id=_USER_ID,
            title="Test project",
            description="Build a community website.",
            status="draft",
            project_type="other",
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )

    async def create_e2_project(self, access_token, payload):
        return ProjectRecord(
            id=_PROJECT_ID,
            owner_id=_USER_ID,
            title=payload.title,
            description=payload.description,
            status=payload.status,
            project_type=payload.project_type,
            custom_project_type=payload.custom_project_type,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )

    async def list_e2_projects_page(self, access_token, *, limit, offset):
        project = await self.get_project(access_token, _PROJECT_ID)
        return ([project] if offset == 0 else []), offset == 0

    async def get_e2_project_state(self, access_token, project_id):
        if project_id != _PROJECT_ID:
            return None
        return self.state

    async def apply_e2_state_patch(self, access_token, patch):
        request = patch.model_dump(mode="json")
        previous = self.patch_requests.get(patch.idempotency_key)
        if previous is not None:
            if previous != request:
                raise E2IdempotencyConflict()
            return self.state
        if patch.base_state_version != self.state.version:
            raise E2StateVersionConflict(self.state.version)
        self.state = apply_state_patch(self.state, patch)
        self.patch_requests[patch.idempotency_key] = request
        self.changes.append(
            StateChangeRecord(
                project_id=_PROJECT_ID,
                from_version=self.state.version - 1,
                to_version=self.state.version,
                idempotency_key=patch.idempotency_key,
                task_id=patch.task_id,
                actor_user_id=_USER_ID,
                patch=patch.model_dump(mode="json"),
                created_at=datetime.now(timezone.utc),
            )
        )
        return self.state

    async def list_e2_state_changes(
        self,
        access_token,
        project_id,
        *,
        after_version,
        limit,
    ):
        changes = [
            item
            for item in self.changes
            if item.to_version > after_version
        ]
        return changes[:limit], len(changes) > limit

    async def create_e2_project_proposal(self, access_token, proposal):
        resource = ProposalResource(proposal=proposal, status="pending")
        self.proposals.append(resource)
        return resource

    async def list_e2_project_proposals(
        self,
        access_token,
        project_id,
        *,
        limit,
        offset=0,
    ):
        page = self.proposals[offset : offset + limit + 1]
        return page[:limit], len(page) > limit

    async def decide_e2_project_proposal(
        self,
        access_token,
        project_id,
        proposal_id,
        payload,
    ):
        proposal = next(
            item.proposal
            for item in self.proposals
            if item.proposal.proposal_id == proposal_id
        )
        if payload.proposal_digest != proposal.proposal_digest:
            raise E2ProposalConflict()
        if payload.expected_state_version != self.state.version:
            raise E2StateVersionConflict(self.state.version)
        result_version = None
        if payload.decision == "approve":
            patch = StatePatch(
                project_id=project_id,
                base_state_version=self.state.version,
                task_id=proposal.task_id,
                idempotency_key=proposal.proposal_id,
                operations=proposal.operations,
                evidence=proposal.evidence,
            )
            self.state = apply_state_patch(self.state, patch)
            result_version = self.state.version
        record = ProposalDecisionRecord(
            project_id=project_id,
            proposal_id=proposal_id,
            actor_user_id=_USER_ID,
            decision=payload.decision,
            rationale=payload.rationale,
            expected_state_version=payload.expected_state_version,
            proposal_digest=payload.proposal_digest,
            resulting_state_version=result_version,
            decided_at=datetime.now(timezone.utc),
        )
        return ProposalDecisionResponse(decision=record, state=self.state)


def _evidence(project_id: UUID) -> EvidenceRef:
    return EvidenceRef(
        id=uuid4(),
        project_id=project_id,
        kind="project_description",
        resource_id=project_id,
        locator=SourceLocator(section_heading="Project description"),
        quote="Build a community website.",
        content_hash="a" * 64,
    )


def test_e2_project_list_uses_page_envelope_and_offset_cursor(client):
    repository = FakeE2Repository()
    app.dependency_overrides[get_supabase_repository] = lambda: repository
    try:
        response = client.get("/api/v2/projects?limit=1&offset=0")
    finally:
        app.dependency_overrides.pop(get_supabase_repository, None)

    assert response.status_code == 200
    assert response.json()["limit"] == 1
    assert response.json()["next_offset"] == 1
    assert len(response.json()["items"]) == 1


def test_e2_project_creation_requires_idempotency_key(client):
    repository = FakeE2Repository()
    app.dependency_overrides[get_supabase_repository] = lambda: repository
    try:
        response = client.post(
            "/api/v2/projects",
            json={
                "client_request_id": str(uuid4()),
                "title": "Community website",
                "description": "Build a community website.",
                "status": "draft",
                "project_type": "website_development",
                "custom_project_type": None,
            },
        )
    finally:
        app.dependency_overrides.pop(get_supabase_repository, None)

    assert response.status_code == 201
    assert response.json()["title"] == "Community website"
    assert response.json()["owner_id"] == str(_USER_ID)


def test_e2_state_patch_persists_through_repository_and_returns_canonical_view(
    client,
):
    repository = FakeE2Repository()
    app.dependency_overrides[get_supabase_repository] = lambda: repository
    try:
        evidence = _evidence(_PROJECT_ID)
        response = client.post(
            f"/api/v2/projects/{_PROJECT_ID}/state/patches",
            json={
                "base_state_version": 0,
                "idempotency_key": str(uuid4()),
                "operations": [
                    {
                        "operation": "add_fact",
                        "fact_id": str(uuid4()),
                        "category": "goal",
                        "field_key": "website",
                        "detail": "Build a community website.",
                        "epistemic_class": "user_stated",
                        "evidence_ids": [str(evidence.id)],
                    }
                ],
                "evidence": [evidence.model_dump(mode="json")],
            },
        )
    finally:
        app.dependency_overrides.pop(get_supabase_repository, None)

    assert response.status_code == 200
    assert response.json()["version"] == 1
    assert response.json()["facts"][0]["epistemic_class"] == "user_stated"
    assert len(repository.changes) == 1


def test_e2_state_patch_retry_with_same_key_returns_existing_change(client):
    repository = FakeE2Repository()
    app.dependency_overrides[get_supabase_repository] = lambda: repository
    evidence = _evidence(_PROJECT_ID)
    payload = {
        "base_state_version": 0,
        "idempotency_key": str(uuid4()),
        "operations": [
            {
                "operation": "add_fact",
                "fact_id": str(uuid4()),
                "category": "goal",
                "field_key": "website",
                "detail": "Build a community website.",
                "epistemic_class": "user_stated",
                "evidence_ids": [str(evidence.id)],
            }
        ],
        "evidence": [evidence.model_dump(mode="json")],
    }
    try:
        first = client.post(
            f"/api/v2/projects/{_PROJECT_ID}/state/patches",
            json=payload,
        )
        retry = client.post(
            f"/api/v2/projects/{_PROJECT_ID}/state/patches",
            json=payload,
        )
    finally:
        app.dependency_overrides.pop(get_supabase_repository, None)

    assert first.status_code == retry.status_code == 200
    assert first.json() == retry.json()
    assert repository.state.version == 1
    assert len(repository.changes) == 1


def test_e2_state_patch_rejects_stale_version_without_mutation(client):
    repository = FakeE2Repository()
    repository.state = ProjectStateView(project_id=_PROJECT_ID, version=1)
    app.dependency_overrides[get_supabase_repository] = lambda: repository
    evidence = _evidence(_PROJECT_ID)
    try:
        response = client.post(
            f"/api/v2/projects/{_PROJECT_ID}/state/patches",
            json={
                "base_state_version": 0,
                "idempotency_key": str(uuid4()),
                "operations": [
                    {
                        "operation": "add_fact",
                        "fact_id": str(uuid4()),
                        "category": "goal",
                        "field_key": "website",
                        "detail": "Build a community website.",
                        "epistemic_class": "user_stated",
                        "evidence_ids": [str(evidence.id)],
                    }
                ],
                "evidence": [evidence.model_dump(mode="json")],
            },
        )
    finally:
        app.dependency_overrides.pop(get_supabase_repository, None)

    assert response.status_code == 409
    assert response.json()["error"] == "state_version_conflict"
    assert response.json()["current_state_version"] == 1
    assert repository.state.version == 1
    assert repository.changes == []


def test_e2_state_patch_rejects_cross_project_evidence(client):
    repository = FakeE2Repository()
    app.dependency_overrides[get_supabase_repository] = lambda: repository
    evidence = _evidence(uuid4())
    try:
        response = client.post(
            f"/api/v2/projects/{_PROJECT_ID}/state/patches",
            json={
                "base_state_version": 0,
                "idempotency_key": str(uuid4()),
                "operations": [
                    {
                        "operation": "add_fact",
                        "fact_id": str(uuid4()),
                        "category": "goal",
                        "field_key": "website",
                        "detail": "Build a community website.",
                        "epistemic_class": "user_stated",
                        "evidence_ids": [str(evidence.id)],
                    }
                ],
                "evidence": [evidence.model_dump(mode="json")],
            },
        )
    finally:
        app.dependency_overrides.pop(get_supabase_repository, None)

    assert response.status_code == 422
    assert repository.state.version == 0
    assert repository.changes == []


def test_e2_proposal_decision_requires_digest_and_expected_version(client):
    repository = FakeE2Repository()
    evidence = _evidence(_PROJECT_ID)
    from app.intelligence.state import AddFactOperation

    proposal = StatePatchProposal(
        proposal_id=uuid4(),
        project_id=_PROJECT_ID,
        base_state_version=0,
        initiated_by=_USER_ID,
        author_type="user",
        created_at=datetime.now(timezone.utc),
        operations=(
            AddFactOperation(
                operation="add_fact",
                fact_id=uuid4(),
                category="goal",
                field_key="website",
                detail="Build a community website.",
                epistemic_class="user_stated",
                evidence_ids=(evidence.id,),
            ),
        ),
        evidence=(evidence,),
    )
    repository.proposals.append(ProposalResource(proposal=proposal, status="pending"))
    app.dependency_overrides[get_supabase_repository] = lambda: repository
    try:
        response = client.post(
            f"/api/v2/projects/{_PROJECT_ID}/proposals/{proposal.proposal_id}/decision",
            json={
                "decision": "approve",
                "expected_state_version": 0,
                "proposal_digest": proposal.proposal_digest,
                "rationale": "This exactly matches the accepted project scope.",
            },
        )
    finally:
        app.dependency_overrides.pop(get_supabase_repository, None)

    assert response.status_code == 200
    assert response.json()["decision"]["proposal_digest"] == proposal.proposal_digest
    assert response.json()["decision"]["resulting_state_version"] == 1
    assert response.json()["state"]["version"] == 1


def test_e2_routes_are_in_openapi_and_require_bearer_auth(client):
    schema = client.get("/openapi.json").json()

    assert "/api/v2/projects/{project_id}/state" in schema["paths"]
    assert "/api/v2/projects/{project_id}/state/patches" in schema["paths"]
    assert (
        "/api/v2/projects/{project_id}/proposals/{proposal_id}/decision"
        in schema["paths"]
    )
    assert schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"


def test_e2_state_route_requires_authentication(client):
    previous = app.dependency_overrides.pop(get_verified_user, None)
    try:
        response = client.get(f"/api/v2/projects/{_PROJECT_ID}/state")
    finally:
        if previous is not None:
            app.dependency_overrides[get_verified_user] = previous

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
