"""Request-scoped Supabase REST access using the caller's verified JWT."""

import hashlib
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
from app.intelligence.api_contracts import (
    E2ProjectCreateRequest,
    ProposalDecisionRecord,
    ProposalDecisionRequest,
    ProposalDecisionResponse,
    ProposalPage,
    ProposalResource,
    StateChangeRecord,
)
from app.intelligence.interaction_contracts import (
    E2ConversationRecord,
    E2DocumentBlockRecord,
    E2DocumentRecord,
    E2MemoryRecord,
    E2MessageRecord,
    E2ResearchRecord,
    E2TaskEventRecord,
    E2TaskRecord,
    E2UsageStatus,
)
from app.intelligence.state import ProjectStateView, StatePatch, StatePatchProposal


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


class E2ResourceNotFound(RuntimeError):
    """Raised when an E2 resource is not visible to the caller."""


class E2StateVersionConflict(RuntimeError):
    """Raised when a canonical-state write targets a stale version."""

    def __init__(self, current_version: int) -> None:
        super().__init__("Project state changed; reload before applying.")
        self.current_version = current_version


class E2IdempotencyConflict(RuntimeError):
    """Raised when an idempotency key is reused for different content."""


class E2ProposalConflict(RuntimeError):
    """Raised when a proposal is stale, changed, or already decided."""


class E2RateLimited(RuntimeError):
    """Raised when an atomic E2 rolling-window rate limit is reached."""

    def __init__(self, retry_after: int) -> None:
        super().__init__("The E2 request rate limit was reached.")
        self.retry_after = max(1, retry_after)


class E2TaskConflict(RuntimeError):
    """Raised when a task cannot enter the requested state."""


class E2PaidExecutionDisabled(RuntimeError):
    """Raised when the locked zero-dollar budget blocks paid provider execution."""


class SupabaseInvalidRequest(SupabaseUnavailable):
    """Raised when a database RPC rejects validated input."""


class E2InteractionInvalidRequest(SupabaseInvalidRequest):
    """Raised when an E2 interaction request fails its database contract."""


class SupabaseRepository:
    """Small PostgREST repository; user tokens are passed per request, never cached."""

    def __init__(
        self,
        settings: Settings,
        transport_factory: Callable[[], httpx.AsyncBaseTransport] | None = None,
    ) -> None:
        if settings.supabase_url is None or settings.supabase_anon_key is None:
            raise SupabaseUnavailable("Supabase project storage is not configured.")
        self._supabase_url = str(settings.supabase_url).rstrip("/")
        self._base_url = f"{str(settings.supabase_url).rstrip('/')}/rest/v1"
        self._anon_key = settings.supabase_anon_key.get_secret_value()
        self._document_bucket = settings.e2_document_bucket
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
        if response.status_code == 400:
            try:
                error = response.json()
            except ValueError:
                error = None
            if isinstance(error, dict) and error.get("code") == "22023":
                raise SupabaseInvalidRequest("Supabase rejected the E2 request.")
            if isinstance(error, dict) and error.get("code") == "42501":
                raise SupabaseTokenRejected(
                    "Supabase rejected the authenticated request."
                )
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
            if function.startswith("e2_"):
                return data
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

    @staticmethod
    def _e2_not_found(data: dict[str, Any]) -> None:
        if data.get("error") == "not_found":
            raise E2ResourceNotFound("E2 resource not found.")

    @staticmethod
    def _e2_interaction_error(data: dict[str, Any]) -> None:
        error = data.get("error")
        if error is None:
            return
        if error == "not_found":
            raise E2ResourceNotFound("E2 resource not found.")
        if error == "idempotency_conflict":
            raise E2IdempotencyConflict(
                "The idempotency key was already used for different content."
            )
        if error == "state_version_conflict":
            current_version = data.get("current_state_version")
            if not isinstance(current_version, int):
                raise SupabaseUnavailable(
                    "Supabase returned an invalid state-version conflict."
                )
            raise E2StateVersionConflict(current_version)
        if error == "rate_limited":
            retry_after = data.get("retry_after")
            if not isinstance(retry_after, int) or retry_after < 1:
                raise SupabaseUnavailable("Supabase returned an invalid rate-limit response.")
            raise E2RateLimited(retry_after)
        if error == "paid_execution_disabled":
            raise E2PaidExecutionDisabled(
                "Paid provider execution is disabled by the approved zero budgets."
            )
        if error in {"usage_control_unavailable", "storage_unavailable"}:
            raise SupabaseUnavailable("E2 safety controls are unavailable.")
        if error in {"task_terminal", "task_conflict"}:
            raise E2TaskConflict("The task cannot transition from its current state.")
        if error in {"unauthorized", "invalid_request", "known_positive_cost_required"}:
            raise E2InteractionInvalidRequest(
                "Supabase rejected the E2 interaction request."
            )
        raise SupabaseUnavailable("Supabase returned an unknown E2 interaction error.")

    @staticmethod
    def _e2_interaction_projection(
        model: type[Any],
        record: Any,
    ) -> Any:
        if not isinstance(record, dict):
            raise SupabaseUnavailable("Supabase returned an invalid E2 interaction record.")
        allowed = set(model.model_fields)
        try:
            return model.model_validate(
                {key: value for key, value in record.items() if key in allowed}
            )
        except (ValidationError, TypeError) as exc:
            raise SupabaseUnavailable(
                "Supabase returned an invalid E2 interaction record."
            ) from exc

    async def create_e2_conversation(
        self,
        access_token: str,
        project_id: UUID,
        client_request_id: UUID,
        title: str,
    ) -> tuple[E2ConversationRecord, bool]:
        data = await self._rpc(
            "e2_interaction_create_conversation",
            access_token,
            {
                "p_project_id": str(project_id),
                "p_client_request_id": str(client_request_id),
                "p_title": title,
            },
        )
        self._e2_interaction_error(data)
        return (
            self._e2_interaction_projection(E2ConversationRecord, data),
            bool(data.get("duplicate", False)),
        )

    async def list_e2_conversations(
        self,
        access_token: str,
        project_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[E2ConversationRecord], bool]:
        data = await self._request(
            "GET",
            "e2_conversations",
            access_token,
            params={
                "select": (
                    "id,project_id,created_by,title,status,message_count,created_at,updated_at"
                ),
                "project_id": f"eq.{project_id}",
                "order": "updated_at.desc,id.desc",
                "limit": str(limit + 1),
                "offset": str(offset),
            },
        )
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid E2 conversation page.")
        records = [
            self._e2_interaction_projection(E2ConversationRecord, item)
            for item in data[:limit]
        ]
        return records, len(data) > limit

    async def get_e2_conversation(
        self,
        access_token: str,
        project_id: UUID,
        conversation_id: UUID,
    ) -> E2ConversationRecord | None:
        data = await self._request(
            "GET",
            "e2_conversations",
            access_token,
            params={
                "select": (
                    "id,project_id,created_by,title,status,message_count,created_at,updated_at"
                ),
                "project_id": f"eq.{project_id}",
                "id": f"eq.{conversation_id}",
                "limit": "1",
            },
        )
        if not isinstance(data, list) or not data:
            return None
        return self._e2_interaction_projection(E2ConversationRecord, data[0])

    async def list_e2_messages(
        self,
        access_token: str,
        project_id: UUID,
        conversation_id: UUID,
        *,
        limit: int,
        before_position: int | None,
    ) -> tuple[list[E2MessageRecord], bool]:
        params = {
            "select": (
                "id,project_id,conversation_id,task_id,position,role,content,"
                "client_request_id,created_at"
            ),
            "project_id": f"eq.{project_id}",
            "conversation_id": f"eq.{conversation_id}",
            "order": "position.desc",
            "limit": str(limit + 1),
        }
        if before_position is not None:
            params["position"] = f"lt.{before_position}"
        data = await self._request(
            "GET",
            "e2_messages",
            access_token,
            params=params,
        )
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid E2 message page.")
        has_more = len(data) > limit
        records = [
            self._e2_interaction_projection(E2MessageRecord, item)
            for item in data[:limit]
        ]
        records.reverse()
        return records, has_more

    async def submit_e2_message(
        self,
        access_token: str,
        project_id: UUID,
        conversation_id: UUID,
        client_request_id: UUID,
        content: str,
        expected_state_version: int,
        action: str,
        ip_fingerprint: str,
        request_signature: str,
    ) -> tuple[E2MessageRecord, E2TaskRecord, bool]:
        data = await self._rpc(
            "e2_interaction_submit_message",
            access_token,
            {
                "p_project_id": str(project_id),
                "p_conversation_id": str(conversation_id),
                "p_client_request_id": str(client_request_id),
                "p_content": content,
                "p_expected_state_version": expected_state_version,
                "p_action": action,
                "p_ip_fingerprint": ip_fingerprint,
                "p_request_signature": request_signature,
            },
        )
        self._e2_interaction_error(data)
        return (
            self._e2_interaction_projection(E2MessageRecord, data.get("user_message")),
            self._e2_interaction_projection(E2TaskRecord, data.get("task")),
            bool(data.get("duplicate", False)),
        )

    async def submit_e2_task(
        self,
        access_token: str,
        project_id: UUID,
        *,
        conversation_id: UUID | None,
        task_type: str,
        idempotency_key: UUID,
        expected_state_version: int | None,
        input_payload: dict[str, object],
        ip_fingerprint: str,
        request_signature: str,
    ) -> tuple[E2TaskRecord, bool]:
        data = await self._rpc(
            "e2_interaction_submit_task",
            access_token,
            {
                "p_project_id": str(project_id),
                "p_conversation_id": (
                    str(conversation_id) if conversation_id is not None else None
                ),
                "p_task_type": task_type,
                "p_idempotency_key": str(idempotency_key),
                "p_expected_state_version": expected_state_version,
                "p_input_payload": input_payload,
                "p_ip_fingerprint": ip_fingerprint,
                "p_request_signature": request_signature,
            },
        )
        self._e2_interaction_error(data)
        return (
            self._e2_interaction_projection(E2TaskRecord, data.get("task")),
            bool(data.get("duplicate", False)),
        )

    async def list_e2_tasks(
        self,
        access_token: str,
        project_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[E2TaskRecord], bool]:
        data = await self._request(
            "GET",
            "e2_tasks",
            access_token,
            params={
                "select": (
                    "id,project_id,conversation_id,initiating_user_id,task_type,"
                    "idempotency_key,request_digest,expected_state_version,status,"
                    "attempt_number,fencing_token,lease_expires_at,cancellation_requested,"
                    "error_code,error_detail,created_at,updated_at,completed_at"
                ),
                "project_id": f"eq.{project_id}",
                "order": "created_at.desc,id.desc",
                "limit": str(limit + 1),
                "offset": str(offset),
            },
        )
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid E2 task page.")
        records = [
            self._e2_interaction_projection(E2TaskRecord, item)
            for item in data[:limit]
        ]
        return records, len(data) > limit

    async def get_e2_task(
        self,
        access_token: str,
        task_id: UUID,
    ) -> E2TaskRecord | None:
        data = await self._request(
            "GET",
            "e2_tasks",
            access_token,
            params={
                "select": (
                    "id,project_id,conversation_id,initiating_user_id,task_type,"
                    "idempotency_key,request_digest,expected_state_version,status,"
                    "attempt_number,fencing_token,lease_expires_at,cancellation_requested,"
                    "error_code,error_detail,created_at,updated_at,completed_at"
                ),
                "id": f"eq.{task_id}",
                "limit": "1",
            },
        )
        if not isinstance(data, list) or not data:
            return None
        return self._e2_interaction_projection(E2TaskRecord, data[0])

    async def list_e2_task_events(
        self,
        access_token: str,
        task_id: UUID,
        *,
        after_event_id: int,
        limit: int,
    ) -> tuple[list[E2TaskEventRecord], bool]:
        data = await self._request(
            "GET",
            "e2_task_events",
            access_token,
            params={
                "select": (
                    "task_id,project_id,event_id,event_type,occurred_at,attempt,stage,payload"
                ),
                "task_id": f"eq.{task_id}",
                "event_id": f"gt.{after_event_id}",
                "order": "event_id.asc",
                "limit": str(limit + 1),
            },
        )
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid E2 event page.")
        records = [
            self._e2_interaction_projection(E2TaskEventRecord, item)
            for item in data[:limit]
        ]
        return records, len(data) > limit

    async def cancel_e2_task(
        self,
        access_token: str,
        task_id: UUID,
    ) -> E2TaskRecord:
        data = await self._rpc(
            "e2_interaction_cancel_task",
            access_token,
            {"p_task_id": str(task_id)},
        )
        self._e2_interaction_error(data)
        return self._e2_interaction_projection(E2TaskRecord, data)

    async def get_e2_usage_status(self, access_token: str) -> E2UsageStatus:
        data = await self._rpc(
            "e2_interaction_usage_status",
            access_token,
            {},
        )
        self._e2_interaction_error(data)
        return self._e2_interaction_projection(E2UsageStatus, data)

    async def create_e2_memory(
        self,
        access_token: str,
        *,
        client_request_id: UUID,
        scope: str,
        project_id: UUID | None,
        conversation_id: UUID | None,
        memory_type: str,
        content: str,
        source_id: UUID | None,
    ) -> E2MemoryRecord:
        data = await self._rpc(
            "e2_interaction_create_memory",
            access_token,
            {
                "p_client_request_id": str(client_request_id),
                "p_scope": scope,
                "p_project_id": str(project_id) if project_id else None,
                "p_conversation_id": (
                    str(conversation_id) if conversation_id else None
                ),
                "p_memory_type": memory_type,
                "p_content": content,
                "p_source_id": str(source_id) if source_id else None,
            },
        )
        self._e2_interaction_error(data)
        return self._e2_interaction_projection(E2MemoryRecord, data)

    async def list_e2_memory(
        self,
        access_token: str,
        *,
        scope: str,
        project_id: UUID | None,
        conversation_id: UUID | None,
        limit: int,
    ) -> list[E2MemoryRecord]:
        params = {
            "select": (
                "id,scope,owner_user_id,project_id,conversation_id,memory_type,"
                "content,epistemic_class,source_id,source_kind,status,version,"
                "created_at,updated_at"
            ),
            "scope": f"eq.{scope}",
            "status": "eq.active",
            "order": "updated_at.desc",
            "limit": str(limit),
        }
        if project_id is not None:
            params["project_id"] = f"eq.{project_id}"
        if conversation_id is not None:
            params["conversation_id"] = f"eq.{conversation_id}"
        data = await self._request(
            "GET", "e2_memories", access_token, params=params
        )
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid E2 memory page.")
        return [
            self._e2_interaction_projection(E2MemoryRecord, item)
            for item in data
        ]

    async def retrieve_e2_memory(
        self,
        access_token: str,
        *,
        scope: str,
        project_id: UUID | None,
        conversation_id: UUID | None,
        query: str,
        limit: int,
    ) -> list[E2MemoryRecord]:
        data = await self._request(
            "POST",
            "rpc/e2_interaction_retrieve_memory",
            access_token,
            body={
                "p_scope": scope,
                "p_project_id": str(project_id) if project_id else None,
                "p_conversation_id": (
                    str(conversation_id) if conversation_id else None
                ),
                "p_query": query,
                "p_limit": limit,
            },
        )
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid E2 memory result.")
        return [
            self._e2_interaction_projection(E2MemoryRecord, item)
            for item in data
        ]

    async def create_e2_research_record(
        self,
        access_token: str,
        project_id: UUID,
        *,
        client_request_id: UUID,
        source_url: str,
        title: str,
        excerpt: str,
        content_hash: str,
        evidence_locator: dict[str, object],
    ) -> E2ResearchRecord:
        data = await self._rpc(
            "e2_interaction_create_research_record",
            access_token,
            {
                "p_project_id": str(project_id),
                "p_client_request_id": str(client_request_id),
                "p_source_url": source_url,
                "p_title": title,
                "p_excerpt": excerpt,
                "p_content_hash": content_hash,
                "p_evidence_locator": evidence_locator,
            },
        )
        self._e2_interaction_error(data)
        return self._e2_interaction_projection(E2ResearchRecord, data)

    async def list_e2_research_records(
        self,
        access_token: str,
        project_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[E2ResearchRecord], bool]:
        data = await self._request(
            "GET",
            "e2_research_records",
            access_token,
            params={
                "select": (
                    "id,project_id,created_by,source_url,title,excerpt,content_hash,"
                    "evidence_locator,epistemic_class,verification_status,freshness_status,"
                    "recorded_at,created_at"
                ),
                "project_id": f"eq.{project_id}",
                "order": "created_at.desc,id.desc",
                "limit": str(limit + 1),
                "offset": str(offset),
            },
        )
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid E2 research page.")
        records = [
            self._e2_interaction_projection(E2ResearchRecord, item)
            for item in data[:limit]
        ]
        return records, len(data) > limit

    async def create_e2_document(
        self,
        access_token: str,
        project_id: UUID,
        *,
        client_request_id: UUID,
        filename: str,
        media_type: str,
        document_format: str,
        byte_size: int,
        content_hash: str,
    ) -> tuple[E2DocumentRecord, str, str, bool]:
        if self._document_bucket is None:
            raise SupabaseUnavailable("A private E2 document bucket is not configured.")
        data = await self._rpc(
            "e2_interaction_create_document",
            access_token,
            {
                "p_project_id": str(project_id),
                "p_client_request_id": str(client_request_id),
                "p_filename": filename,
                "p_media_type": media_type,
                "p_format": document_format,
                "p_byte_size": byte_size,
                "p_content_hash": content_hash,
            },
        )
        self._e2_interaction_error(data)
        record = self._e2_interaction_projection(E2DocumentRecord, data)
        duplicate = bool(data.get("duplicate", False))
        upload_url, upload_token = await self._create_signed_upload_url(
            access_token,
            record.storage_path,
        )
        return record, upload_url, upload_token, duplicate

    async def _create_signed_upload_url(
        self,
        access_token: str,
        storage_path: str,
    ) -> tuple[str, str]:
        if self._document_bucket is None:
            raise SupabaseUnavailable("A private E2 document bucket is not configured.")
        headers = {
            "apikey": self._anon_key,
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        }
        transport = self._transport_factory() if self._transport_factory else None
        url = (
            f"{self._supabase_url}/storage/v1/object/upload/sign/"
            f"{self._document_bucket}/{storage_path}"
        )
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(15.0),
                transport=transport,
            ) as client:
                response = await client.post(
                    url,
                    headers=headers,
                    json={"upsert": False},
                )
        except httpx.RequestError as exc:
            raise SupabaseUnavailable(
                "Supabase private document storage is unavailable."
            ) from exc
        if response.status_code == 401:
            raise SupabaseTokenRejected("Supabase rejected the authenticated request.")
        if response.status_code == 404:
            raise SupabaseUnavailable(
                "The configured E2 document bucket is not available."
            )
        if not 200 <= response.status_code < 300:
            raise SupabaseUnavailable(
                "Supabase could not create a private document upload URL."
            )
        try:
            payload = response.json()
            signed_path = payload["url"]
            token = payload["token"]
        except (ValueError, KeyError, TypeError) as exc:
            raise SupabaseUnavailable(
                "Supabase returned an invalid document upload URL."
            ) from exc
        if not isinstance(signed_path, str) or not isinstance(token, str):
            raise SupabaseUnavailable("Supabase returned an invalid document upload URL.")
        if signed_path.startswith("/"):
            signed_path = f"{self._supabase_url}/storage/v1{signed_path}"
        elif not signed_path.startswith("https://"):
            raise SupabaseUnavailable("Supabase returned an invalid document upload URL.")
        return signed_path, token

    async def get_e2_document(
        self,
        access_token: str,
        document_id: UUID,
    ) -> E2DocumentRecord | None:
        data = await self._request(
            "GET",
            "e2_documents",
            access_token,
            params={
                "select": (
                    "id,project_id,uploaded_by,filename,media_type,format,byte_size,"
                    "content_hash,storage_path,extraction_status,ocr_used,created_at,updated_at"
                ),
                "id": f"eq.{document_id}",
                "limit": "1",
            },
        )
        if not isinstance(data, list) or not data:
            return None
        return self._e2_interaction_projection(E2DocumentRecord, data[0])

    async def list_e2_documents(
        self,
        access_token: str,
        project_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[E2DocumentRecord], bool]:
        data = await self._request(
            "GET",
            "e2_documents",
            access_token,
            params={
                "select": (
                    "id,project_id,uploaded_by,filename,media_type,format,byte_size,"
                    "content_hash,storage_path,extraction_status,ocr_used,created_at,updated_at"
                ),
                "project_id": f"eq.{project_id}",
                "order": "created_at.desc,id.desc",
                "limit": str(limit + 1),
                "offset": str(offset),
            },
        )
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid E2 document page.")
        records = [
            self._e2_interaction_projection(E2DocumentRecord, item)
            for item in data[:limit]
        ]
        return records, len(data) > limit

    async def retrieve_e2_document_blocks(
        self,
        access_token: str,
        *,
        project_id: UUID,
        document_id: UUID,
        query: str,
        after_order: int,
        limit: int,
    ) -> tuple[list[E2DocumentBlockRecord], bool]:
        data = await self._request(
            "POST",
            "rpc/e2_interaction_retrieve_document_blocks",
            access_token,
            body={
                "p_project_id": str(project_id),
                "p_document_id": str(document_id),
                "p_query": query,
                "p_after_order": after_order,
                "p_limit": limit + 1,
            },
        )
        if not isinstance(data, list):
            raise SupabaseUnavailable(
                "Supabase returned an invalid E2 document retrieval result."
            )
        records = [
            self._e2_interaction_projection(E2DocumentBlockRecord, item)
            for item in data[:limit]
        ]
        return records, len(data) > limit

    async def complete_e2_document_upload(
        self,
        access_token: str,
        document: E2DocumentRecord,
        *,
        max_bytes: int,
    ) -> dict[str, Any]:
        if self._document_bucket is None:
            raise SupabaseUnavailable("A private E2 document bucket is not configured.")
        if document.byte_size > max_bytes:
            raise E2InteractionInvalidRequest(
                "Document exceeds the configured byte limit."
            )
        headers = {
            "apikey": self._anon_key,
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/octet-stream",
        }
        object_url = (
            f"{self._supabase_url}/storage/v1/object/authenticated/"
            f"{self._document_bucket}/{document.storage_path}"
        )
        transport = self._transport_factory() if self._transport_factory else None
        digest = hashlib.sha256()
        byte_count = 0
        prefix = bytearray()
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(30.0),
                transport=transport,
            ) as client:
                async with client.stream("GET", object_url, headers=headers) as response:
                    if response.status_code == 401:
                        raise SupabaseTokenRejected(
                            "Supabase rejected the authenticated request."
                        )
                    if response.status_code == 404:
                        raise E2ResourceNotFound("Uploaded document was not found.")
                    if not 200 <= response.status_code < 300:
                        raise SupabaseUnavailable(
                            "Supabase could not verify the uploaded document."
                        )
                    async for chunk in response.aiter_bytes():
                        byte_count += len(chunk)
                        if byte_count > max_bytes:
                            raise E2InteractionInvalidRequest(
                                "Uploaded document exceeds the configured byte limit."
                            )
                        if len(prefix) < 16:
                            prefix.extend(chunk[: 16 - len(prefix)])
                        digest.update(chunk)
        except httpx.RequestError as exc:
            raise SupabaseUnavailable(
                "Supabase private document storage is unavailable."
            ) from exc
        if byte_count != document.byte_size:
            raise E2InteractionInvalidRequest(
                "Uploaded document size did not match its declaration."
            )
        if digest.hexdigest().casefold() != document.content_hash.casefold():
            raise E2InteractionInvalidRequest(
                "Uploaded document hash did not match its declaration."
            )
        self._validate_e2_document_signature(document.format, bytes(prefix))
        data = await self._rpc(
            "e2_interaction_complete_document_upload",
            access_token,
            {"p_document_id": str(document.id)},
        )
        self._e2_interaction_error(data)
        return {
            "document": self._e2_interaction_projection(
                E2DocumentRecord, data.get("document")
            ),
            "task": self._e2_interaction_projection(E2TaskRecord, data.get("task")),
            "duplicate": bool(data.get("duplicate", False)),
        }

    @staticmethod
    def _validate_e2_document_signature(document_format: str, prefix: bytes) -> None:
        if document_format == "pdf" and not prefix.startswith(b"%PDF-"):
            raise E2InteractionInvalidRequest(
                "Uploaded file is not a valid PDF signature."
            )
        if document_format in {"docx", "xlsx"} and not prefix.startswith(b"PK\x03\x04"):
            raise E2InteractionInvalidRequest(
                "Uploaded file is not a valid Office document."
            )
        if document_format in {"txt", "markdown", "csv"}:
            try:
                prefix.decode("utf-8-sig", errors="strict")
            except UnicodeDecodeError as exc:
                raise E2InteractionInvalidRequest(
                    "Uploaded text document is not valid UTF-8."
                ) from exc

    async def get_e2_project_state(
        self,
        access_token: str,
        project_id: UUID,
    ) -> ProjectStateView | None:
        data = await self._rpc(
            "e2_project_state_view",
            access_token,
            {"p_project_id": str(project_id)},
        )
        self._e2_not_found(data)
        try:
            return ProjectStateView.model_validate(data)
        except (ValidationError, TypeError) as exc:
            raise SupabaseUnavailable("Supabase returned an invalid E2 state.") from exc

    async def list_e2_state_changes(
        self,
        access_token: str,
        project_id: UUID,
        *,
        after_version: int,
        limit: int,
    ) -> tuple[list[StateChangeRecord], bool]:
        data = await self._request(
            "GET",
            "e2_state_changes",
            access_token,
            params={
                "select": (
                    "project_id,from_version,to_version,idempotency_key,task_id,"
                    "actor_user_id,patch,created_at"
                ),
                "project_id": f"eq.{project_id}",
                "to_version": f"gt.{after_version}",
                "order": "to_version.asc",
                "limit": str(limit + 1),
            },
        )
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid E2 changes response.")
        has_more = len(data) > limit
        try:
            return (
                [StateChangeRecord.model_validate(row) for row in data[:limit]],
                has_more,
            )
        except (ValidationError, TypeError) as exc:
            raise SupabaseUnavailable("Supabase returned invalid E2 changes.") from exc

    async def apply_e2_state_patch(
        self,
        access_token: str,
        patch: StatePatch,
    ) -> ProjectStateView:
        data = await self._rpc(
            "e2_apply_state_patch",
            access_token,
            {
                "p_project_id": str(patch.project_id),
                "p_base_state_version": patch.base_state_version,
                "p_task_id": str(patch.task_id) if patch.task_id else None,
                "p_idempotency_key": str(patch.idempotency_key),
                "p_operations": [
                    operation.model_dump(mode="json")
                    for operation in patch.operations
                ],
                "p_evidence": [
                    item.model_dump(mode="json")
                    for item in patch.evidence
                ],
            },
        )
        error = data.get("error")
        if error == "not_found":
            raise E2ResourceNotFound("Project not found.")
        if error == "idempotency_conflict":
            raise E2IdempotencyConflict("Idempotency key conflicts with another patch.")
        if error == "state_version_conflict":
            raise E2StateVersionConflict(int(data.get("current_version", 0)))
        state = data.get("state")
        try:
            return ProjectStateView.model_validate(state)
        except (ValidationError, TypeError) as exc:
            raise SupabaseUnavailable("Supabase returned an invalid E2 state.") from exc

    async def create_e2_project_proposal(
        self,
        access_token: str,
        proposal: StatePatchProposal,
    ) -> ProposalResource:
        data = await self._rpc(
            "e2_create_project_proposal",
            access_token,
            {
                "p_project_id": str(proposal.project_id),
                "p_proposal": proposal.model_dump(mode="json"),
            },
        )
        error = data.get("error")
        if error == "not_found":
            raise E2ResourceNotFound("Project not found.")
        if error == "state_version_conflict":
            raise E2StateVersionConflict(int(data.get("current_version", 0)))
        if error == "idempotency_conflict":
            raise E2IdempotencyConflict("Proposal ID conflicts with different content.")
        try:
            return ProposalResource(
                proposal=data["proposal"],
                status=data["status"],
            )
        except (KeyError, ValidationError, TypeError) as exc:
            raise SupabaseUnavailable("Supabase returned an invalid E2 proposal.") from exc

    async def list_e2_project_proposals(
        self,
        access_token: str,
        project_id: UUID,
        *,
        limit: int,
        offset: int = 0,
    ) -> tuple[list[ProposalResource], bool]:
        data = await self._request(
            "GET",
            "e2_project_proposals",
            access_token,
            params={
                "select": "proposal_body,status",
                "project_id": f"eq.{project_id}",
                "order": "created_at.desc,id.desc",
                "limit": str(limit + 1),
                "offset": str(offset),
            },
        )
        if not isinstance(data, list):
            raise SupabaseUnavailable("Supabase returned an invalid E2 proposals response.")
        has_more = len(data) > limit
        try:
            items = [
                ProposalResource(
                    proposal=row["proposal_body"],
                    status=row["status"],
                )
                for row in data[:limit]
            ]
        except (KeyError, ValidationError, TypeError) as exc:
            raise SupabaseUnavailable("Supabase returned invalid E2 proposals.") from exc
        return items, has_more

    async def list_e2_projects_page(
        self,
        access_token: str,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[ProjectRecord], bool]:
        data = await self._request(
            "GET",
            "projects",
            access_token,
            params={
                "select": (
                    "id,owner_id,title,description,status,project_type,"
                    "custom_project_type,created_at,updated_at"
                ),
                "order": "created_at.desc,id.desc",
                "limit": str(limit + 1),
                "offset": str(offset),
            },
        )
        records = self._project_records(data)
        return records[:limit], len(records) > limit

    async def create_e2_project(
        self,
        access_token: str,
        payload: E2ProjectCreateRequest,
    ) -> ProjectRecord:
        data = await self._rpc(
            "e2_create_project",
            access_token,
            {
                "p_client_request_id": str(payload.client_request_id),
                "p_project": payload.model_dump(
                    mode="json",
                    exclude={"client_request_id"},
                ),
            },
        )
        if data.get("error") == "idempotency_conflict":
            raise E2IdempotencyConflict(
                "Project request ID conflicts with different content."
            )
        try:
            return ProjectRecord.model_validate(data["project"])
        except (KeyError, ValidationError, TypeError) as exc:
            raise SupabaseUnavailable(
                "Supabase returned an invalid E2 project."
            ) from exc

    async def decide_e2_project_proposal(
        self,
        access_token: str,
        project_id: UUID,
        proposal_id: UUID,
        payload: ProposalDecisionRequest,
    ) -> ProposalDecisionResponse:
        data = await self._rpc(
            "e2_decide_project_proposal",
            access_token,
            {
                "p_project_id": str(project_id),
                "p_proposal_id": str(proposal_id),
                "p_decision": payload.decision,
                "p_expected_state_version": payload.expected_state_version,
                "p_proposal_digest": payload.proposal_digest,
                "p_rationale": payload.rationale,
            },
        )
        error = data.get("error")
        if error in {"not_found", "proposal_not_found"}:
            raise E2ResourceNotFound("Proposal not found.")
        if error == "state_version_conflict":
            raise E2StateVersionConflict(int(data.get("current_version", 0)))
        if error in {"decision_conflict", "proposal_digest_or_status_conflict"}:
            raise E2ProposalConflict("Proposal changed or has already been decided.")
        try:
            return ProposalDecisionResponse(
                decision=ProposalDecisionRecord.model_validate(data["decision"]),
                state=ProjectStateView.model_validate(data["state"]),
            )
        except (KeyError, ValidationError, TypeError) as exc:
            raise SupabaseUnavailable(
                "Supabase returned an invalid E2 proposal decision."
            ) from exc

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
