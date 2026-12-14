"""Typed contracts and transition rules for durable task execution."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import (
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    computed_field,
    model_validator,
)

from app.intelligence.contracts import _ContractModel


class TaskType(str, Enum):
    UNDERSTAND_PROJECT = "understand_project"
    ANSWER_DISCOVERY = "answer_discovery"
    GENERATE_RECOMMENDATION = "generate_recommendation"
    GENERATE_PLAN = "generate_plan"
    PROCESS_DOCUMENT = "process_document"
    COMPARE_DOCUMENTS = "compare_documents"
    EXECUTE_APPROVED_ACTION = "execute_approved_action"


class TaskStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    CANCEL_REQUESTED = "cancel_requested"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskCreate(_ContractModel):
    """Idempotent task submission metadata; not an API request contract."""

    task_type: TaskType
    project_id: UUID
    initiating_user_id: UUID
    idempotency_key: UUID
    expected_state_version: StrictInt | None = Field(default=None, ge=0)
    conversation_id: UUID | None = None
    input_payload_json: StrictStr

    @model_validator(mode="after")
    def payload_is_bounded(self) -> "TaskCreate":
        try:
            payload = json.loads(self.input_payload_json)
        except json.JSONDecodeError as error:
            raise ValueError("Task input must contain valid JSON.") from error
        if not isinstance(payload, dict):
            raise ValueError("Task input must be a JSON object.")
        if len(self.input_payload_json.encode("utf-8")) > 65536:
            raise ValueError("Task input payload exceeds the 65536-byte limit.")
        if (
            self.task_type
            in {TaskType.GENERATE_PLAN, TaskType.GENERATE_RECOMMENDATION}
            and self.expected_state_version is None
        ):
            raise ValueError(
                "Plan and recommendation tasks require an expected state version."
            )
        return self

    @computed_field
    @property
    def request_digest(self) -> str:
        body = self.model_dump(mode="json", exclude={"request_digest"})
        body["input_payload_json"] = json.loads(self.input_payload_json)
        encoded = json.dumps(
            body,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


class DurableTask(_ContractModel):
    """Durable task projection including idempotency and current lease fences."""

    id: UUID
    task_type: TaskType
    project_id: UUID
    initiating_user_id: UUID
    conversation_id: UUID | None = None
    idempotency_key: UUID
    request_digest: StrictStr = Field(pattern=r"^sha256:[a-f0-9]{64}$")
    expected_state_version: StrictInt | None = Field(default=None, ge=0)
    status: TaskStatus
    attempt_number: StrictInt = Field(ge=0)
    fencing_token: StrictInt | None = Field(default=None, ge=1)
    lease_owner_id: UUID | None = None
    lease_expires_at: datetime | None = None
    cancellation_requested: StrictBool = False
    next_event_id: StrictInt = Field(ge=1)
    created_at: datetime
    updated_at: datetime
    error_code: StrictStr | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def lease_and_timestamp_invariants(self) -> "DurableTask":
        timestamps = [self.created_at, self.updated_at]
        if self.lease_expires_at is not None:
            timestamps.append(self.lease_expires_at)
        if any(value.tzinfo is None or value.utcoffset() is None for value in timestamps):
            raise ValueError("Task timestamps must include a timezone.")
        if self.updated_at < self.created_at:
            raise ValueError("Task update time cannot precede creation.")
        if self.status in {TaskStatus.RUNNING, TaskStatus.CANCEL_REQUESTED}:
            if (
                self.lease_owner_id is None
                or self.fencing_token is None
                or self.lease_expires_at is None
            ):
                raise ValueError("Running tasks require an active fenced lease.")
        elif self.lease_owner_id is not None or self.lease_expires_at is not None:
            raise ValueError("Non-running tasks cannot retain an active worker lease.")
        if (
            self.status
            in {
                TaskStatus.RUNNING,
                TaskStatus.WAITING_APPROVAL,
                TaskStatus.CANCEL_REQUESTED,
                TaskStatus.COMPLETED,
                TaskStatus.FAILED,
            }
            and self.attempt_number == 0
        ):
            raise ValueError("A claimed task must record its first attempt.")
        return self


class TaskAttempt(_ContractModel):
    """One fenced worker attempt and its expiring lease metadata."""

    task_id: UUID
    attempt_number: StrictInt = Field(ge=1)
    fencing_token: StrictInt = Field(ge=1)
    worker_id: UUID | None = None
    status: Literal[
        "claimed",
        "running",
        "succeeded",
        "failed",
        "lease_expired",
        "cancelled",
    ]
    lease_expires_at: datetime | None = None
    started_at: datetime
    completed_at: datetime | None = None

    @model_validator(mode="after")
    def attempt_timestamps_are_consistent(self) -> "TaskAttempt":
        timestamps = [self.started_at]
        if self.lease_expires_at is not None:
            timestamps.append(self.lease_expires_at)
        if self.completed_at is not None:
            timestamps.append(self.completed_at)
        if any(value.tzinfo is None or value.utcoffset() is None for value in timestamps):
            raise ValueError("Task attempt timestamps must include a timezone.")
        if self.completed_at is not None and self.completed_at < self.started_at:
            raise ValueError("Task attempt cannot complete before it starts.")
        if self.status in {"claimed", "running"} and self.lease_expires_at is None:
            raise ValueError("An active attempt requires an expiring lease.")
        if self.status in {"claimed", "running"} and self.worker_id is None:
            raise ValueError("An active attempt requires its worker identity.")
        return self


class TaskEvent(_ContractModel):
    """Persistable event envelope with a stable task-local replay sequence."""

    schema_version: Literal[1] = 1
    event_id: StrictInt = Field(ge=1)
    task_id: UUID
    project_id: UUID
    event_type: Literal[
        "task.created",
        "task.context_retrieval.started",
        "task.context_retrieval.completed",
        "task.model_execution.started",
        "task.model_execution.completed",
        "task.document_processing.started",
        "task.document_processing.progress",
        "task.document_processing.completed",
        "task.state_proposal.created",
        "task.approval_requested",
        "task.action_execution.started",
        "task.action_execution.completed",
        "task.completed",
        "task.failed",
        "task.retry_scheduled",
        "task.cancel_requested",
        "task.cancelled",
    ]
    occurred_at: datetime
    attempt: StrictInt = Field(ge=0)
    stage: StrictStr = Field(min_length=1, max_length=100)
    payload: tuple["TaskEventField", ...] = Field(default=(), max_length=100)

    @model_validator(mode="after")
    def timestamp_and_payload_are_valid(self) -> "TaskEvent":
        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            raise ValueError("Task event timestamps must include a timezone.")
        keys = [field.key for field in self.payload]
        if len(keys) != len(set(keys)):
            raise ValueError("Task event payload keys must be unique.")
        return self


class TaskEventField(_ContractModel):
    """Immutable scalar event attribute that can be serialized as JSON data."""

    key: StrictStr = Field(min_length=1, max_length=100)
    value: StrictStr | StrictInt | StrictFloat | StrictBool | None


TaskEvent.model_rebuild()


class OutboxRecord(_ContractModel):
    """Durable publication work linked to an already-persisted event."""

    id: UUID
    task_id: UUID
    event_id: StrictInt = Field(ge=1)
    created_at: datetime
    delivery_status: Literal["pending", "delivered", "failed"]
    delivery_attempts: StrictInt = Field(ge=0)
    delivered_at: datetime | None = None


ALLOWED_TASK_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.QUEUED: frozenset({TaskStatus.RUNNING, TaskStatus.CANCELLED}),
    TaskStatus.RUNNING: frozenset(
        {
            TaskStatus.QUEUED,
            TaskStatus.WAITING_APPROVAL,
            TaskStatus.CANCEL_REQUESTED,
            TaskStatus.COMPLETED,
            TaskStatus.FAILED,
        }
    ),
    TaskStatus.WAITING_APPROVAL: frozenset(
        {TaskStatus.RUNNING, TaskStatus.CANCELLED, TaskStatus.FAILED}
    ),
    TaskStatus.CANCEL_REQUESTED: frozenset(
        {TaskStatus.CANCELLED, TaskStatus.FAILED}
    ),
    TaskStatus.COMPLETED: frozenset(),
    TaskStatus.FAILED: frozenset(),
    TaskStatus.CANCELLED: frozenset(),
}


def validate_task_transition(current: TaskStatus, target: TaskStatus) -> None:
    """Reject invalid or implicit terminal-task resumption."""
    if target not in ALLOWED_TASK_TRANSITIONS[current]:
        raise ValueError(f"Invalid task transition: {current.value} -> {target.value}.")
