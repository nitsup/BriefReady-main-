"""Request-scoped Supabase REST access using the caller's verified JWT."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

import httpx
from pydantic import ValidationError

from app.config import Settings
from app.schemas import (
    AnalysisRunRecord,
    AnalyzeResponse,
    AnalyzeRequest,
    ProjectCreate,
    ProjectRecord,
    ProjectUpdate,
)


class SupabaseUnavailable(RuntimeError):
    """Raised when Supabase configuration or the REST service is unavailable."""


class SupabaseTokenRejected(RuntimeError):
    """Raised when Supabase rejects the caller's JWT after local verification."""


class SupabaseRepository:
    """Small PostgREST repository; user tokens are passed per request, never cached."""

    def __init__(
        self,
        settings: Settings,
        transport_factory: Callable[[], httpx.AsyncBaseTransport] | None = None,
    ) -> None:
        if settings.supabase_url is None or settings.supabase_anon_key is None:
            raise SupabaseUnavailable("Supabase project storage is not configured.")
        self._base_url = f"{str(settings.supabase_url).rstrip('/')}/rest/v1"
        self._anon_key = settings.supabase_anon_key.get_secret_value()
        self._transport_factory = transport_factory

    async def _request(
        self,
        method: str,
        table: str,
        access_token: str,
        *,
        params: dict[str, str] | None = None,
        body: dict[str, Any] | None = None,
        prefer: str | None = None,
    ) -> Any:
        headers = {
            "apikey": self._anon_key,
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        }
        if prefer is not None:
            headers["Prefer"] = prefer
        transport = self._transport_factory() if self._transport_factory else None
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(15.0),
                transport=transport,
            ) as client:
                response = await client.request(
                    method,
                    f"{self._base_url}/{table}",
                    headers=headers,
                    params=params,
                    json=body,
                )
        except httpx.RequestError as exc:
            raise SupabaseUnavailable("Supabase project storage is unavailable.") from exc

        if response.status_code == 401:
            raise SupabaseTokenRejected("Supabase rejected the authenticated request.")
        if not 200 <= response.status_code < 300:
            raise SupabaseUnavailable("Supabase project storage could not complete the request.")
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise SupabaseUnavailable("Supabase returned an invalid response.") from exc

    @staticmethod
    def _project_records(data: Any) -> list[ProjectRecord]:
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid project response.")
        try:
            return [ProjectRecord.model_validate(item) for item in data]
        except (ValidationError, TypeError) as exc:
            raise SupabaseUnavailable("Supabase returned an invalid project response.") from exc

    @staticmethod
    def _analysis_records(data: Any) -> list[AnalysisRunRecord]:
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid analysis response.")
        try:
            return [AnalysisRunRecord.model_validate(item) for item in data]
        except (ValidationError, TypeError) as exc:
            raise SupabaseUnavailable("Supabase returned an invalid analysis response.") from exc

    async def create_project(
        self,
        access_token: str,
        payload: ProjectCreate,
    ) -> ProjectRecord:
        data = await self._request(
            "POST",
            "projects",
            access_token,
            params={"select": "id,owner_id,title,description,status,created_at,updated_at"},
            body=payload.model_dump(mode="json"),
            prefer="return=representation",
        )
        records = self._project_records(data)
        if len(records) != 1:
            raise SupabaseUnavailable("Supabase did not return the created project.")
        return records[0]

    async def list_projects(self, access_token: str) -> list[ProjectRecord]:
        data = await self._request(
            "GET",
            "projects",
            access_token,
            params={
                "select": "id,owner_id,title,description,status,created_at,updated_at",
                "order": "created_at.desc",
            },
        )
        return self._project_records(data)

    async def get_project(
        self,
        access_token: str,
        project_id: UUID,
    ) -> ProjectRecord | None:
        data = await self._request(
            "GET",
            "projects",
            access_token,
            params={
                "select": "id,owner_id,title,description,status,created_at,updated_at",
                "id": f"eq.{project_id}",
                "limit": "1",
            },
        )
        records = self._project_records(data)
        return records[0] if records else None

    async def update_project(
        self,
        access_token: str,
        project_id: UUID,
        payload: ProjectUpdate,
    ) -> ProjectRecord | None:
        data = await self._request(
            "PATCH",
            "projects",
            access_token,
            params={
                "select": "id,owner_id,title,description,status,created_at,updated_at",
                "id": f"eq.{project_id}",
            },
            body=payload.model_dump(mode="json", exclude_unset=True),
            prefer="return=representation",
        )
        records = self._project_records(data)
        return records[0] if records else None

    async def delete_project(self, access_token: str, project_id: UUID) -> bool:
        data = await self._request(
            "DELETE",
            "projects",
            access_token,
            params={
                "select": "id",
                "id": f"eq.{project_id}",
            },
            prefer="return=representation",
        )
        return bool(self._project_records(data))

    async def create_analysis_run(
        self,
        access_token: str,
        project_id: UUID,
        request: AnalyzeRequest,
        result: AnalyzeResponse,
    ) -> AnalysisRunRecord:
        data = await self._request(
            "POST",
            "analysis_runs",
            access_token,
            params={
                "select": "id,project_id,original_text,preset,result,created_at",
            },
            body={
                "project_id": str(project_id),
                "original_text": request.original_text,
                "preset": request.preset,
                "result": result.model_dump(mode="json"),
            },
            prefer="return=representation",
        )
        records = self._analysis_records(data)
        if len(records) != 1:
            raise SupabaseUnavailable("Supabase did not return the saved analysis.")
        return records[0]

    async def list_analysis_runs(
        self,
        access_token: str,
        project_id: UUID,
    ) -> list[AnalysisRunRecord]:
        data = await self._request(
            "GET",
            "analysis_runs",
            access_token,
            params={
                "select": "id,project_id,original_text,preset,result,created_at",
                "project_id": f"eq.{project_id}",
                "order": "created_at.desc",
            },
        )
        return self._analysis_records(data)

    async def get_analysis_run(
        self,
        access_token: str,
        project_id: UUID,
        run_id: UUID,
    ) -> AnalysisRunRecord | None:
        data = await self._request(
            "GET",
            "analysis_runs",
            access_token,
            params={
                "select": "id,project_id,original_text,preset,result,created_at",
                "project_id": f"eq.{project_id}",
                "id": f"eq.{run_id}",
                "limit": "1",
            },
        )
        records = self._analysis_records(data)
        return records[0] if records else None
