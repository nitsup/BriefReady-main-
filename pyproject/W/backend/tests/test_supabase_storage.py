"""Supabase REST request isolation and payload tests."""

import asyncio
import json

import httpx

from app.config import Settings
from app.schemas import ProjectCreate
from app.supabase_storage import SupabaseRepository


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
