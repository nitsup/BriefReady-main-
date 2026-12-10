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
    ConversationCreate,
    ConversationDetail,
    ConversationMessage,
    ConversationRecord,
    ConversationSummary,
    ConversationUpdate,
    DiscoveryState,
    ProjectCreate,
    ProjectRecord,
    ProjectUpdate,
    PlanCreate,
    PlanRecord,
    PlanMilestone,
    PlanTask,
)


class SupabaseUnavailable(RuntimeError):
    """Raised when Supabase configuration or the REST service is unavailable."""


class SupabaseTokenRejected(RuntimeError):
    """Raised when Supabase rejects the caller's JWT after local verification."""


class ConversationNotFound(RuntimeError):
    """Raised when a conversation or its suggestion is not visible to the caller."""


class ConversationConflict(RuntimeError):
    """Raised when a conversation version or idempotency key conflicts."""


class PlanNotFound(RuntimeError):
    """Raised when a plan or project is not visible to the caller."""


class PlanConflict(RuntimeError):
    """Raised when plan context or idempotency conflicts."""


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

    async def check_connectivity(self) -> None:
        """Check PostgREST reachability without accessing project data."""
        transport = self._transport_factory() if self._transport_factory else None
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(2.0),
                transport=transport,
            ) as client:
                async with client.stream(
                    "GET",
                    f"{self._base_url}/",
                    headers={"apikey": self._anon_key, "Accept": "application/json"},
                ) as response:
                    if not 200 <= response.status_code < 300:
                        raise SupabaseUnavailable(
                            "Supabase project storage is unavailable."
                        )
        except httpx.RequestError as exc:
            raise SupabaseUnavailable(
                "Supabase project storage is unavailable."
            ) from exc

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

    @staticmethod
    def _conversation_summaries(data: Any) -> list[ConversationSummary]:
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid conversation response.")
        try:
            return [ConversationSummary.model_validate(item) for item in data]
        except (ValidationError, TypeError) as exc:
            raise SupabaseUnavailable(
                "Supabase returned an invalid conversation response."
            ) from exc

    @staticmethod
    def _conversation_record(data: Any) -> ConversationRecord:
        try:
            return ConversationRecord.model_validate(data)
        except (ValidationError, TypeError) as exc:
            raise SupabaseUnavailable(
                "Supabase returned an invalid conversation response."
            ) from exc

    @staticmethod
    def _conversation_messages(data: Any) -> list[ConversationMessage]:
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned invalid conversation messages.")
        try:
            return [ConversationMessage.model_validate(item) for item in data]
        except (ValidationError, TypeError) as exc:
            raise SupabaseUnavailable(
                "Supabase returned invalid conversation messages."
            ) from exc

    async def _rpc(
        self,
        function: str,
        access_token: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        data = await self._request(
            "POST",
            f"rpc/{function}",
            access_token,
            body=payload,
        )
        if not isinstance(data, dict):
            raise SupabaseUnavailable("Supabase returned an invalid conversation response.")
        error = data.get("error")
        if error is not None:
            if function == "create_project_plan_revision":
                return data
            if not isinstance(error, str):
                raise SupabaseUnavailable("Supabase could not update the conversation.")
            if error in {"not_found", "suggestion_not_found"}:
                raise ConversationNotFound("Conversation not found.")
            if error in {
                "version_conflict",
                "idempotency_conflict",
                "decision_conflict",
                "archived",
            }:
                raise ConversationConflict(
                    "The conversation changed. Reload and try again."
                )
            raise SupabaseUnavailable("Supabase could not update the conversation.")
        return data

    async def create_project(
        self,
        access_token: str,
        payload: ProjectCreate,
    ) -> ProjectRecord:
        data = await self._request(
            "POST",
            "projects",
            access_token,
            params={"select": "id,owner_id,title,description,status,project_type,custom_project_type,created_at,updated_at"},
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
                "select": "id,owner_id,title,description,status,project_type,custom_project_type,created_at,updated_at",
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
                "select": "id,owner_id,title,description,status,project_type,custom_project_type,created_at,updated_at",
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
                "select": "id,owner_id,title,description,status,project_type,custom_project_type,created_at,updated_at",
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

    async def create_conversation(
        self,
        access_token: str,
        project_id: UUID,
        payload: ConversationCreate,
    ) -> ConversationRecord:
        data = await self._request(
            "POST",
            "project_conversations",
            access_token,
            params={
                "select": (
                    "id,project_id,title,status,state,version,created_at,updated_at"
                ),
            },
            body={
                "project_id": str(project_id),
                "title": payload.title,
            },
            prefer="return=representation",
        )
        records = [self._conversation_record(item) for item in data] if isinstance(
            data, list
        ) else []
        if len(records) != 1:
            raise SupabaseUnavailable("Supabase did not return the created conversation.")
        return records[0]

    async def list_conversations(
        self,
        access_token: str,
        project_id: UUID,
    ) -> list[ConversationSummary]:
        data = await self._request(
            "GET",
            "project_conversations",
            access_token,
            params={
                "select": (
                    "id,project_id,title,status,version,created_at,updated_at"
                ),
                "project_id": f"eq.{project_id}",
                "order": "updated_at.desc",
            },
        )
        return self._conversation_summaries(data)

    async def get_conversation(
        self,
        access_token: str,
        project_id: UUID,
        conversation_id: UUID,
    ) -> ConversationDetail | None:
        data = await self._request(
            "GET",
            "project_conversations",
            access_token,
            params={
                "select": (
                    "id,project_id,title,status,state,version,created_at,updated_at"
                ),
                "project_id": f"eq.{project_id}",
                "id": f"eq.{conversation_id}",
                "limit": "1",
            },
        )
        records = (
            [self._conversation_record(item) for item in data]
            if isinstance(data, list)
            else []
        )
        if not records:
            return None

        messages = await self._request(
            "GET",
            "conversation_messages",
            access_token,
            params={
                "select": (
                    "id,conversation_id,position,role,content,client_request_id,"
                    "state_version,provider,provider_model,provider_request_id,"
                    "provider_metadata,created_at"
                ),
                "conversation_id": f"eq.{conversation_id}",
                "order": "position.asc",
            },
        )
        return ConversationDetail(
            conversation=records[0],
            messages=self._conversation_messages(messages),
        )

    async def update_conversation(
        self,
        access_token: str,
        project_id: UUID,
        conversation_id: UUID,
        payload: ConversationUpdate,
    ) -> ConversationRecord | None:
        data = await self._request(
            "PATCH",
            "project_conversations",
            access_token,
            params={
                "select": (
                    "id,project_id,title,status,state,version,created_at,updated_at"
                ),
                "project_id": f"eq.{project_id}",
                "id": f"eq.{conversation_id}",
            },
            body=payload.model_dump(mode="json", exclude_unset=True),
            prefer="return=representation",
        )
        records = (
            [self._conversation_record(item) for item in data]
            if isinstance(data, list)
            else []
        )
        return records[0] if records else None

    async def append_conversation_turn(
        self,
        access_token: str,
        project_id: UUID,
        conversation_id: UUID,
        client_request_id: UUID,
        expected_version: int,
        user_message_id: UUID,
        user_content: str,
        assistant_content: str,
        next_state: DiscoveryState,
        generated_title: str | None = None,
    ) -> tuple[ConversationRecord, ConversationMessage, ConversationMessage]:
        data = await self._rpc(
            "append_project_conversation_turn_v2",
            access_token,
            {
                "p_project_id": str(project_id),
                "p_conversation_id": str(conversation_id),
                "p_client_request_id": str(client_request_id),
                "p_expected_version": expected_version,
                "p_user_message_id": str(user_message_id),
                "p_user_content": user_content,
                "p_assistant_content": assistant_content,
                "p_next_state": next_state.model_dump(
                    mode="json", exclude_none=True
                ),
                "p_generated_title": generated_title,
            },
        )
        error = data.get("error")
        if error == "not_found":
            raise ConversationNotFound("Conversation not found.")
        if error in {
            "version_conflict",
            "idempotency_conflict",
            "archived",
        }:
            raise ConversationConflict(
                "The conversation changed or cannot accept this turn."
            )
        if error == "incomplete_turn":
            raise SupabaseUnavailable("Supabase returned an incomplete saved turn.")
        try:
            return (
                self._conversation_record(data["conversation"]),
                ConversationMessage.model_validate(data["user_message"]),
                ConversationMessage.model_validate(data["assistant_message"]),
            )
        except (KeyError, ValidationError, TypeError) as exc:
            raise SupabaseUnavailable(
                "Supabase returned an invalid conversation turn."
            ) from exc

    async def update_conversation_message_provider_metadata(
        self,
        access_token: str,
        conversation_id: UUID,
        message_id: UUID,
        metadata: dict[str, object],
    ) -> ConversationMessage:
        request_id = metadata.get("request_id")
        model = metadata.get("model")
        data = await self._request(
            "PATCH",
            "conversation_messages",
            access_token,
            params={
                "select": (
                    "id,conversation_id,position,role,content,client_request_id,"
                    "state_version,provider,provider_model,provider_request_id,"
                    "provider_metadata,created_at"
                ),
                "conversation_id": f"eq.{conversation_id}",
                "id": f"eq.{message_id}",
            },
            body={
                "provider": "adaption",
                "provider_model": str(model) if isinstance(model, str) else None,
                "provider_request_id": str(request_id) if isinstance(request_id, str) else None,
                "provider_metadata": metadata,
            },
            prefer="return=representation",
        )
        messages = self._conversation_messages(data)
        if len(messages) != 1:
            raise SupabaseUnavailable("Supabase did not return the provider metadata update.")
        return messages[0]

    async def get_plan_by_request_id(
        self,
        access_token: str,
        project_id: UUID,
        conversation_id: UUID,
        client_request_id: UUID,
    ) -> PlanRecord | None:
        data = await self._request(
            "GET",
            "project_plans",
            access_token,
            params={
                "select": "*",
                "project_id": f"eq.{project_id}",
                "conversation_id": f"eq.{conversation_id}",
                "client_request_id": f"eq.{client_request_id}",
                "limit": "1",
            },
        )
        records = data if isinstance(data, list) else []
        if not records:
            return None
        return await self._hydrate_plan(access_token, records[0])

    async def _hydrate_plan(
        self,
        access_token: str,
        plan_row: dict[str, Any],
    ) -> PlanRecord:
        plan_id = plan_row["id"]
        milestones_data = await self._request(
            "GET", "project_plan_milestones", access_token,
            params={"select": "*", "plan_id": f"eq.{plan_id}", "order": "position.asc"},
        )
        tasks_data = await self._request(
            "GET", "project_plan_tasks", access_token,
            params={"select": "*", "plan_id": f"eq.{plan_id}", "order": "position.asc"},
        )
        try:
            payload = dict(plan_row)
            payload["dynamic_sections"] = plan_row.get("dynamic_sections") or []
            payload["milestones"] = [
                PlanMilestone.model_validate({
                    "id": item["id"], "position": item["position"],
                    "title": item["title"], "description": item["description"],
                    "acceptance_criteria": item.get("acceptance_criteria") or [],
                }) for item in (milestones_data or [])
            ]
            payload["tasks"] = [
                PlanTask.model_validate({
                    "id": item["id"], "milestone_id": item["milestone_id"],
                    "position": item["position"], "title": item["title"],
                    "description": item["description"],
                    "acceptance_criteria": item["acceptance_criteria"],
                    "effort": item.get("effort"),
                    "evidence_quotes": item.get("evidence_quotes") or [],
                }) for item in (tasks_data or [])
            ]
            return PlanRecord.model_validate(payload)
        except (ValidationError, KeyError, TypeError) as exc:
            raise SupabaseUnavailable("Supabase returned an invalid plan response.") from exc

    async def list_plans(
        self,
        access_token: str,
        project_id: UUID,
    ) -> list[PlanRecord]:
        data = await self._request(
            "GET",
            "project_plans",
            access_token,
            params={"select": "*", "project_id": f"eq.{project_id}", "order": "revision.desc"},
        )
        rows = data if isinstance(data, list) else []
        return [await self._hydrate_plan(access_token, row) for row in rows]

    async def get_plan(
        self,
        access_token: str,
        project_id: UUID,
        plan_id: UUID,
    ) -> PlanRecord | None:
        data = await self._request(
            "GET",
            "project_plans",
            access_token,
            params={"select": "*", "project_id": f"eq.{project_id}", "id": f"eq.{plan_id}", "limit": "1"},
        )
        rows = data if isinstance(data, list) else []
        return await self._hydrate_plan(access_token, rows[0]) if rows else None

    async def create_plan_revision(
        self,
        access_token: str,
        project_id: UUID,
        payload: PlanCreate,
        plan: PlanRecord,
    ) -> PlanRecord:
        data = await self._rpc(
            "create_project_plan_revision",
            access_token,
            {
                "p_project_id": str(project_id),
                "p_conversation_id": str(payload.conversation_id),
                "p_expected_version": payload.expected_conversation_version,
                "p_client_request_id": str(payload.client_request_id),
                "p_plan": plan.model_dump(mode="json"),
            },
        )
        if data.get("error") is not None:
            error = data["error"]
            if error == "not_found":
                raise PlanNotFound("Project or conversation not found.")
            if error in {"version_conflict", "idempotency_conflict"}:
                raise PlanConflict("The plan context changed or conflicts.")
        plan_row = data.get("plan")
        if not isinstance(plan_row, dict):
            raise SupabaseUnavailable("Supabase returned an invalid plan response.")
        return await self._hydrate_plan(access_token, plan_row)

    async def decide_conversation_suggestion(
        self,
        access_token: str,
        project_id: UUID,
        conversation_id: UUID,
        suggestion_id: UUID,
        status: str,
        expected_version: int,
    ) -> ConversationRecord:
        data = await self._rpc(
            "decide_project_conversation_suggestion_v2",
            access_token,
            {
                "p_project_id": str(project_id),
                "p_conversation_id": str(conversation_id),
                "p_suggestion_id": str(suggestion_id),
                "p_status": status,
                "p_expected_version": expected_version,
            },
        )
        error = data.get("error")
        if error in {"not_found", "suggestion_not_found"}:
            raise ConversationNotFound("Suggestion not found.")
        if error in {
            "version_conflict",
            "decision_conflict",
            "project_changed",
        }:
            raise ConversationConflict(
                "The conversation or project changed. Reload and review the proposal."
            )
        try:
            return self._conversation_record(data["conversation"])
        except (KeyError, ValidationError, TypeError) as exc:
            raise SupabaseUnavailable(
                "Supabase returned an invalid conversation response."
            ) from exc
