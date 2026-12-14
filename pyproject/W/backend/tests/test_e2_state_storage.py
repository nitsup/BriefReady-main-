"""Caller-JWT RPC contract tests for E2 state persistence."""

import asyncio
import json
from uuid import UUID, uuid4

import httpx
import pytest

from app.config import Settings
from app.intelligence.api_contracts import E2ProjectCreateRequest, ProposalDecisionRequest
from app.intelligence.state import (
    AddFactOperation,
    EvidenceRef,
    SourceLocator,
    StatePatch,
)
from app.supabase_storage import (
    E2IdempotencyConflict,
    E2StateVersionConflict,
    SupabaseInvalidRequest,
    SupabaseRepository,
)


_PROJECT_ID = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
_USER_JWT = "verified-user-jwt"


def _state_payload(version: int = 0):
    return {
        "project_id": str(_PROJECT_ID),
        "version": version,
        "schema_version": 1,
        "facts": [],
        "questions": [],
        "conflicts": [],
        "recommendations": [],
        "decisions": [],
    }


def _repository(handler):
    return SupabaseRepository(
        Settings(
            supabase_url="https://briefready-test.supabase.co",
            supabase_anon_key="public-anon-key",
        ),
        transport_factory=lambda: httpx.MockTransport(handler),
    )


def test_e2_state_read_uses_verified_caller_jwt_and_parses_view():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["authorization"] = request.headers["authorization"]
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=_state_payload())

    repository = _repository(handler)
    state = asyncio.run(repository.get_e2_project_state(_USER_JWT, _PROJECT_ID))

    assert state is not None
    assert state.version == 0
    assert captured == {
        "path": "/rest/v1/rpc/e2_project_state_view",
        "authorization": f"Bearer {_USER_JWT}",
        "body": {"p_project_id": str(_PROJECT_ID)},
    }


def test_e2_project_page_requests_one_extra_record_for_next_offset():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["authorization"] = request.headers["authorization"]
        captured["query"] = dict(request.url.params)
        return httpx.Response(
            200,
            json=[
                {
                    "id": f"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa{suffix}",
                    "owner_id": "11111111-1111-4111-8111-111111111111",
                    "title": f"Project {suffix}",
                    "description": "",
                    "status": "draft",
                    "project_type": "other",
                    "custom_project_type": None,
                    "created_at": "2026-12-14T00:00:00Z",
                    "updated_at": "2026-12-14T00:00:00Z",
                }
                for suffix in ("1", "2", "3")
            ],
        )

    items, has_more = asyncio.run(
        _repository(handler).list_e2_projects_page(
            _USER_JWT,
            limit=2,
            offset=4,
        )
    )

    assert len(items) == 2
    assert has_more is True
    assert captured["authorization"] == f"Bearer {_USER_JWT}"
    assert captured["query"]["limit"] == "3"
    assert captured["query"]["offset"] == "4"
    assert captured["query"]["order"] == "created_at.desc,id.desc"


def test_e2_project_create_rpc_sends_client_key_and_never_accepts_owner_id():
    captured = {}
    request_id = uuid4()

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["authorization"] = request.headers["authorization"]
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "project": {
                    "id": str(_PROJECT_ID),
                    "owner_id": "11111111-1111-4111-8111-111111111111",
                    "title": "Community website",
                    "description": "Build a community website.",
                    "status": "draft",
                    "project_type": "website_development",
                    "custom_project_type": None,
                    "created_at": "2026-12-14T00:00:00Z",
                    "updated_at": "2026-12-14T00:00:00Z",
                }
            },
        )

    project = asyncio.run(
        _repository(handler).create_e2_project(
            _USER_JWT,
            E2ProjectCreateRequest(
                client_request_id=request_id,
                title="Community website",
                description="Build a community website.",
                project_type="website_development",
            ),
        )
    )

    assert project.title == "Community website"
    assert captured["path"] == "/rest/v1/rpc/e2_create_project"
    assert captured["authorization"] == f"Bearer {_USER_JWT}"
    assert captured["body"]["p_client_request_id"] == str(request_id)
    assert "owner_id" not in captured["body"]["p_project"]


def test_e2_project_create_rpc_maps_reused_key_conflict():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": "idempotency_conflict"})

    with pytest.raises(E2IdempotencyConflict):
        asyncio.run(
            _repository(handler).create_e2_project(
                _USER_JWT,
                E2ProjectCreateRequest(
                    client_request_id=uuid4(),
                    title="Community website",
                    project_type="website_development",
                ),
            )
        )


def test_e2_state_patch_rpc_sends_typed_operations_and_caller_jwt():
    captured = {}
    evidence = EvidenceRef(
        id=uuid4(),
        project_id=_PROJECT_ID,
        kind="project_description",
        resource_id=_PROJECT_ID,
        locator=SourceLocator(section_heading="Project description"),
        quote="Build a community website.",
        content_hash="a" * 64,
    )
    operation = AddFactOperation(
        operation="add_fact",
        fact_id=uuid4(),
        category="goal",
        field_key="website",
        detail="Build a community website.",
        epistemic_class="user_stated",
        evidence_ids=(evidence.id,),
    )
    patch = StatePatch(
        project_id=_PROJECT_ID,
        base_state_version=0,
        idempotency_key=uuid4(),
        operations=(operation,),
        evidence=(evidence,),
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["authorization"] = request.headers["authorization"]
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "state": _state_payload(1),
                "change": {
                    "from_version": 0,
                    "to_version": 1,
                },
            },
        )

    state = asyncio.run(_repository(handler).apply_e2_state_patch(_USER_JWT, patch))

    assert state.version == 1
    assert captured["path"] == "/rest/v1/rpc/e2_apply_state_patch"
    assert captured["authorization"] == f"Bearer {_USER_JWT}"
    assert captured["body"]["p_base_state_version"] == 0
    assert captured["body"]["p_operations"][0]["operation"] == "add_fact"
    assert captured["body"]["p_evidence"][0]["content_hash"] == "a" * 64


@pytest.mark.parametrize(
    ("payload", "exception"),
    [
        (
            {"error": "state_version_conflict", "current_version": 4},
            E2StateVersionConflict,
        ),
        ({"error": "idempotency_conflict"}, E2IdempotencyConflict),
    ],
)
def test_e2_patch_rpc_maps_version_and_idempotency_conflicts(payload, exception):
    evidence = EvidenceRef(
        id=uuid4(),
        project_id=_PROJECT_ID,
        kind="project_description",
        resource_id=_PROJECT_ID,
        locator=SourceLocator(section_heading="Project description"),
        quote="Build a community website.",
        content_hash="a" * 64,
    )
    patch = StatePatch(
        project_id=_PROJECT_ID,
        base_state_version=0,
        idempotency_key=uuid4(),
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

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    with pytest.raises(exception) as error:
        asyncio.run(_repository(handler).apply_e2_state_patch(_USER_JWT, patch))
    if isinstance(error.value, E2StateVersionConflict):
        assert error.value.current_version == 4


def test_e2_proposal_decision_rationale_is_trimmed_for_stable_replay():
    request = ProposalDecisionRequest(
        decision="approve",
        expected_state_version=2,
        proposal_digest="sha256:" + "b" * 64,
        rationale="  Reviewed and approved.  ",
    )

    assert request.rationale == "Reviewed and approved."


def test_e2_proposal_digest_and_decision_are_passed_to_atomic_rpc():
    project_id = _PROJECT_ID
    proposal_id = uuid4()
    request = ProposalDecisionRequest(
        decision="approve",
        expected_state_version=2,
        proposal_digest="sha256:" + "b" * 64,
        rationale="Reviewed and approved.",
    )
    captured = {}

    async def handler(http_request: httpx.Request) -> httpx.Response:
        captured["path"] = http_request.url.path
        captured["authorization"] = http_request.headers["authorization"]
        captured["body"] = json.loads(http_request.content)
        return httpx.Response(
            200,
            json={
                "decision": {
                    "project_id": str(project_id),
                    "proposal_id": str(proposal_id),
                    "actor_user_id": "11111111-1111-4111-8111-111111111111",
                    "decision": "approve",
                    "rationale": "Reviewed and approved.",
                    "expected_state_version": 2,
                    "proposal_digest": request.proposal_digest,
                    "resulting_state_version": 3,
                    "decided_at": "2026-12-14T00:00:00Z",
                },
                "state": _state_payload(3),
            },
        )

    result = asyncio.run(
        _repository(handler).decide_e2_project_proposal(
            _USER_JWT,
            project_id,
            proposal_id,
            request,
        )
    )

    assert result.state.version == 3
    assert result.decision.resulting_state_version == 3
    assert captured["path"] == "/rest/v1/rpc/e2_decide_project_proposal"
    assert captured["authorization"] == f"Bearer {_USER_JWT}"
    assert captured["body"]["p_proposal_digest"] == request.proposal_digest
    assert captured["body"]["p_expected_state_version"] == 2
    assert captured["body"]["p_rationale"] == "Reviewed and approved."


def test_e2_database_validation_error_is_sanitized():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "code": "22023",
                "message": "database detail should not be exposed",
            },
        )

    repository = _repository(handler)
    with pytest.raises(SupabaseInvalidRequest) as error:
        asyncio.run(repository.get_e2_project_state(_USER_JWT, _PROJECT_ID))

    assert str(error.value) == "Supabase rejected the E2 request."
