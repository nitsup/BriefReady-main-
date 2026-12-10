"""Supabase REST request isolation and payload tests."""

import asyncio
import json
from uuid import UUID

import httpx
import pytest

from app.config import Settings
from app.schemas import DiscoveryState, ProjectCreate
from app.supabase_storage import SupabaseRepository, SupabaseUnavailable


def test_supabase_requests_use_original_jwt_per_concurrent_request():
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                request.headers["authorization"],
                request.headers["apikey"],
            )
        )
        return httpx.Response(200, json=[])

    repository = SupabaseRepository(
        Settings(
            supabase_url="https://briefready-test.supabase.co",
            supabase_anon_key="public-anon-key",
        ),
        transport_factory=lambda: httpx.MockTransport(handler),
    )

    async def run_requests():
        await asyncio.gather(
            repository.list_projects("user-a-original-jwt"),
            repository.list_projects("user-b-original-jwt"),
        )

    asyncio.run(run_requests())

    assert sorted(seen) == [
        ("Bearer user-a-original-jwt", "public-anon-key"),
        ("Bearer user-b-original-jwt", "public-anon-key"),
    ]


def test_project_insert_uses_rls_jwt_and_never_sends_owner_id():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["authorization"] = request.headers["authorization"]
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            201,
            json=[
                {
                    "id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                    "owner_id": "11111111-1111-4111-8111-111111111111",
                    "title": "Test",
                    "description": "",
                    "status": "draft",
                    "created_at": "2026-12-08T00:00:00Z",
                    "updated_at": "2026-12-08T00:00:00Z",
                }
            ],
        )

    repository = SupabaseRepository(
        Settings(
            supabase_url="https://briefready-test.supabase.co",
            supabase_anon_key="public-anon-key",
        ),
        transport_factory=lambda: httpx.MockTransport(handler),
    )

    created = asyncio.run(
        repository.create_project(
            "user-original-jwt",
            ProjectCreate(title="Test"),
        )
    )

    assert created.title == "Test"
    assert captured["authorization"] == "Bearer user-original-jwt"
    assert "owner_id" not in captured["body"]


def test_conversation_turn_rpc_uses_the_caller_jwt_and_versioned_state():
    captured = {}
    conversation_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    project_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    user_message_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
    assistant_message_id = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers["authorization"]
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "conversation": {
                    "id": conversation_id,
                    "project_id": project_id,
                    "title": "Discovery",
                    "status": "active",
                    "state": {
                        "version": 1,
                        "confirmed": [],
                        "unresolved_questions": [],
                        "assumptions": [],
                        "conflicts": [],
                        "suggestions": [],
                    },
                    "version": 1,
                    "created_at": "2026-12-08T00:00:00Z",
                    "updated_at": "2026-12-08T00:00:01Z",
                },
                "user_message": {
                    "id": user_message_id,
                    "conversation_id": conversation_id,
                    "position": 1,
                    "role": "user",
                    "content": "Build a website.",
                    "client_request_id": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
                    "state_version": 1,
                    "created_at": "2026-12-08T00:00:01Z",
                },
                "assistant_message": {
                    "id": assistant_message_id,
                    "conversation_id": conversation_id,
                    "position": 2,
                    "role": "assistant",
                    "content": "Who will use the website?",
                    "client_request_id": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
                    "state_version": 1,
                    "created_at": "2026-12-08T00:00:02Z",
                },
            },
        )

    repository = SupabaseRepository(
        Settings(
            supabase_url="https://briefready-test.supabase.co",
            supabase_anon_key="public-anon-key",
        ),
        transport_factory=lambda: httpx.MockTransport(handler),
    )
    result = asyncio.run(
        repository.append_conversation_turn(
            "user-original-jwt",
            UUID(project_id),
            UUID(conversation_id),
            UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"),
            0,
            UUID(user_message_id),
            "Build a website.",
            "Who will use the website?",
            DiscoveryState(version=1),
        )
    )

    assert result[0].version == 1
    assert result[1].position == 1
    assert result[2].role == "assistant"
    assert captured["url"].endswith(
        "/rest/v1/rpc/append_project_conversation_turn_v2"
    )
    assert captured["authorization"] == "Bearer user-original-jwt"
    assert captured["body"]["p_expected_version"] == 0
    assert captured["body"]["p_next_state"]["version"] == 1
    assert captured["body"]["p_generated_title"] is None
    assert not any("owner_id" in key for key in captured["body"])


def test_supabase_connectivity_check_is_read_only_and_bounded():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["apikey"] = request.headers["apikey"]
        captured["authorization"] = request.headers.get("authorization")
        return httpx.Response(200, json={})

    repository = SupabaseRepository(
        Settings(
            supabase_url="https://briefready-test.supabase.co",
            supabase_anon_key="public-anon-key",
        ),
        transport_factory=lambda: httpx.MockTransport(handler),
    )

    asyncio.run(repository.check_connectivity())

    assert captured == {
        "method": "GET",
        "path": "/rest/v1/",
        "apikey": "public-anon-key",
        "authorization": None,
    }


def test_supabase_connectivity_check_reports_non_success_response():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    repository = SupabaseRepository(
        Settings(
            supabase_url="https://briefready-test.supabase.co",
            supabase_anon_key="public-anon-key",
        ),
        transport_factory=lambda: httpx.MockTransport(handler),
    )

    with pytest.raises(SupabaseUnavailable):
        asyncio.run(repository.check_connectivity())


def test_supabase_connectivity_check_maps_network_errors():
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    repository = SupabaseRepository(
        Settings(
            supabase_url="https://briefready-test.supabase.co",
            supabase_anon_key="public-anon-key",
        ),
        transport_factory=lambda: httpx.MockTransport(handler),
    )

    with pytest.raises(SupabaseUnavailable):
        asyncio.run(repository.check_connectivity())
