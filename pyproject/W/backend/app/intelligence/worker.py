"""Restricted PostgreSQL task-worker boundary for E2 execution and recovery."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID, uuid4

import psycopg
from pydantic import ValidationError

from app.config import Settings
from app.intelligence.tasks import DurableTask, TaskStatus, TaskType


PAID_PROVIDER_EXECUTION_ENABLED = False


class WorkerUnavailable(RuntimeError):
    """Raised when the required restricted worker database identity is unavailable."""


class PaidExecutionBlocked(RuntimeError):
    """Raised before provider dispatch when usage or budget controls deny execution."""


class WorkerTaskLease(DurableTask):
    """A claimed, fenced task plus the persisted input required by its worker."""

    input_payload: dict[str, Any]


class WorkerRepository(Protocol):
    """Persistence boundary; each method call completes its DB transaction."""

    async def claim_next_task(
        self,
        worker_id: UUID,
        lease_seconds: int,
    ) -> WorkerTaskLease | None: ...

    async def finish_task(
        self,
        task_id: UUID,
        worker_id: UUID,
        fencing_token: int,
        *,
        status: str,
        error_code: str | None = None,
        error_detail: str | None = None,
        retryable: bool = False,
    ) -> DurableTask: ...


class PostgresWorkerRepository:
    """Call only worker-scoped SQL functions using a restricted direct DB role."""

    def __init__(self, settings: Settings) -> None:
        if settings.e2_worker_database_url is None:
            raise WorkerUnavailable("E2_WORKER_DATABASE_URL is not configured.")
        self._connection_string = (
            settings.e2_worker_database_url.get_secret_value()
        )

    async def _call(self, statement: str, parameters: tuple[Any, ...]) -> Any:
        try:
            async with await psycopg.AsyncConnection.connect(
                self._connection_string,
                connect_timeout=5,
                sslmode="require",
            ) as connection:
                async with connection.cursor() as cursor:
                    if parameters:
                        await cursor.execute(statement, parameters)
                    else:
                        await cursor.execute(statement)
                    row = await cursor.fetchone()
                    await connection.commit()
        except psycopg.Error as exc:
            raise WorkerUnavailable(
                "The restricted E2 worker database operation failed."
            ) from exc
        return row[0] if row else None

    @staticmethod
    def _task_projection(value: Any) -> DurableTask:
        if not isinstance(value, dict):
            raise WorkerUnavailable("The E2 worker returned an invalid task record.")
        allowed = set(DurableTask.model_fields)
        try:
            return DurableTask.model_validate(
                {key: item for key, item in value.items() if key in allowed}
            )
        except (ValidationError, TypeError) as exc:
            raise WorkerUnavailable(
                "The E2 worker returned an invalid task record."
            ) from exc

    async def verify_identity(self) -> None:
        await self._call("SELECT public.e2_worker_assert_identity()", ())

    async def claim_next_task(
        self,
        worker_id: UUID,
        lease_seconds: int,
    ) -> WorkerTaskLease | None:
        result = await self._call(
            "SELECT public.e2_worker_claim_task(%s, %s)",
            (worker_id, lease_seconds),
        )
        if result is None or (
            isinstance(result, dict) and result.get("claimed") is False
        ):
            return None
        if not isinstance(result, dict):
            raise WorkerUnavailable("The E2 worker returned an invalid claim response.")
        if result.get("error"):
            raise WorkerUnavailable("The E2 worker could not claim a task.")
        task = self._task_projection(result.get("task"))
        payload = result.get("input_payload")
        if not isinstance(payload, dict):
            raise WorkerUnavailable("The claimed task input is invalid.")
        try:
            return WorkerTaskLease(
                **task.model_dump(),
                input_payload=payload,
            )
        except ValidationError as exc:
            raise WorkerUnavailable("The claimed task lease is invalid.") from exc

    async def reserve_usage(
        self,
        task_id: UUID,
        attempt_number: int,
        amount_usd: Decimal | None,
        expires_at: datetime,
    ) -> None:
        result = await self._call(
            "SELECT public.e2_worker_reserve_usage(%s, %s, %s, %s)",
            (task_id, attempt_number, amount_usd, expires_at),
        )
        if isinstance(result, dict) and result.get("error") == "paid_execution_disabled":
            raise PaidExecutionBlocked(
                "Paid provider execution is disabled by the approved zero budgets."
            )
        if isinstance(result, dict) and result.get("error"):
            raise WorkerUnavailable("The E2 usage reservation was rejected.")
        raise WorkerUnavailable(
            "Usage reservation returned without a durable reservation."
        )

    async def finish_task(
        self,
        task_id: UUID,
        worker_id: UUID,
        fencing_token: int,
        *,
        status: str,
        error_code: str | None = None,
        error_detail: str | None = None,
        retryable: bool = False,
    ) -> DurableTask:
        result = await self._call(
            "SELECT public.e2_worker_finish_task(%s, %s, %s, %s, %s, %s, NULL, %s)",
            (
                task_id,
                worker_id,
                fencing_token,
                status,
                error_code,
                error_detail,
                retryable,
            ),
        )
        if not isinstance(result, dict) or result.get("error"):
            raise WorkerUnavailable("The E2 worker could not finish the fenced task.")
        task = result.get("task")
        if task is None:
            raise WorkerUnavailable("The E2 worker returned no finished task.")
        return self._task_projection(task)


class TaskWorker:
    """One bounded worker iteration; paid models remain blocked before dispatch."""

    def __init__(
        self,
        repository: WorkerRepository,
        *,
        worker_id: UUID | None = None,
        lease_seconds: int = 60,
    ) -> None:
        if not 10 <= lease_seconds <= 300:
            raise ValueError("Worker lease must be between 10 and 300 seconds.")
        self._repository = repository
        self._worker_id = worker_id or uuid4()
        self._lease_seconds = lease_seconds

    async def run_once(self) -> bool:
        """Claim and durably fail unsupported work without invoking a provider."""
        lease = await self._repository.claim_next_task(
            self._worker_id,
            self._lease_seconds,
        )
        if lease is None:
            return False
        if lease.task_type == TaskType.PROCESS_DOCUMENT:
            error_code = "document_processor_unavailable"
            detail = "No verified document-processing worker is configured."
        else:
            error_code = "paid_execution_disabled"
            detail = "Paid provider execution is disabled by the approved zero budgets."
        await self._repository.finish_task(
            lease.id,
            self._worker_id,
            lease.fencing_token or 0,
            status=TaskStatus.FAILED.value,
            error_code=error_code,
            error_detail=detail,
        )
        return True
