"""HTTP contracts for E2 conversations, tasks, usage, documents, and context."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictBool, StrictInt, StrictStr

from app.intelligence.contracts import _ContractModel


TaskTypeValue = Literal[
    "understand_project",
    "answer_discovery",
    "generate_recommendation",
    "generate_plan",
    "process_document",
    "compare_documents",
    "execute_approved_action",
]
TaskStatusValue = Literal[
    "queued",
    "running",
    "waiting_approval",
    "cancel_requested",
    "completed",
    "failed",
    "cancelled",
]


class E2ConversationCreateRequest(_ContractModel):
    title: StrictStr = Field(default="New conversation", min_length=1, max_length=200)
    client_request_id: UUID


class E2ConversationRecord(_ContractModel):
    id: UUID
    project_id: UUID
    created_by: UUID
    title: StrictStr
    status: Literal["active", "archived"]
    message_count: StrictInt = Field(ge=0)
    created_at: datetime
    updated_at: datetime


class E2ConversationPage(_ContractModel):
    items: tuple[E2ConversationRecord, ...] = Field(max_length=100)
    next_offset: StrictInt | None = Field(default=None, ge=0)
    limit: StrictInt = Field(ge=1, le=100)


class E2MessageRecord(_ContractModel):
    id: UUID
    project_id: UUID
    conversation_id: UUID
    task_id: UUID | None = None
    position: StrictInt = Field(ge=1)
    role: Literal["user", "assistant"]
    content: StrictStr = Field(min_length=1, max_length=10000)
    client_request_id: UUID
    created_at: datetime


class E2MessagePage(_ContractModel):
    items: tuple[E2MessageRecord, ...] = Field(max_length=100)
    next_before_position: StrictInt | None = Field(default=None, ge=1)
    limit: StrictInt = Field(ge=1, le=100)


class E2MessageSubmitRequest(_ContractModel):
    content: StrictStr = Field(min_length=1, max_length=10000)
    client_request_id: UUID
    expected_state_version: StrictInt = Field(ge=0)
    action: Literal["message"] = "message"


class E2TaskSubmitRequest(_ContractModel):
    task_type: Literal[
        "understand_project",
        "answer_discovery",
        "generate_recommendation",
        "generate_plan",
    ]
    idempotency_key: UUID
    conversation_id: UUID | None = None
    expected_state_version: StrictInt | None = Field(default=None, ge=0)
    input_payload: dict[str, object] = Field(default_factory=dict)


class E2TaskRecord(_ContractModel):
    id: UUID
    project_id: UUID
    conversation_id: UUID | None = None
    initiating_user_id: UUID
    task_type: TaskTypeValue
    idempotency_key: UUID
    request_digest: StrictStr
    expected_state_version: StrictInt | None = Field(default=None, ge=0)
    status: TaskStatusValue
    attempt_number: StrictInt = Field(ge=0)
    fencing_token: StrictInt = Field(ge=0)
    lease_expires_at: datetime | None = None
    cancellation_requested: StrictBool
    error_code: StrictStr | None = None
    error_detail: StrictStr | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class E2TaskPage(_ContractModel):
    items: tuple[E2TaskRecord, ...] = Field(max_length=100)
    next_offset: StrictInt | None = Field(default=None, ge=0)
    limit: StrictInt = Field(ge=1, le=100)


class E2TaskSubmissionResponse(_ContractModel):
    task: E2TaskRecord
    duplicate: StrictBool


class E2MessageSubmissionResponse(_ContractModel):
    user_message: E2MessageRecord
    task: E2TaskRecord
    duplicate: StrictBool


class E2TaskEventRecord(_ContractModel):
    schema_version: Literal[1] = 1
    task_id: UUID
    project_id: UUID
    event_id: StrictInt = Field(ge=1)
    event_type: StrictStr = Field(min_length=1, max_length=100)
    occurred_at: datetime
    attempt: StrictInt = Field(ge=0)
    stage: StrictStr = Field(min_length=1, max_length=100)
    payload: dict[str, object] = Field(default_factory=dict)


class E2TaskEventPage(_ContractModel):
    items: tuple[E2TaskEventRecord, ...] = Field(max_length=100)
    next_after_event_id: StrictInt | None = Field(default=None, ge=1)
    limit: StrictInt = Field(ge=1, le=100)


class E2UsageStatus(_ContractModel):
    period_start: datetime
    period_end: datetime
    per_user_monthly_budget_usd: StrictStr
    global_monthly_budget_usd: StrictStr
    paid_execution_enabled: StrictBool
    accounting_status: Literal["operational", "blocked"]
    blocked_reason: StrictStr | None = None


class E2MemoryCreateRequest(_ContractModel):
    client_request_id: UUID
    scope: Literal["user", "project", "conversation"]
    project_id: UUID | None = None
    conversation_id: UUID | None = None
    memory_type: Literal["preference", "fact", "decision", "summary"]
    content: StrictStr = Field(min_length=1, max_length=4000)
    source_id: UUID | None = None


class E2MemoryRecord(_ContractModel):
    id: UUID
    scope: Literal["user", "project", "conversation"]
    owner_user_id: UUID
    project_id: UUID | None = None
    conversation_id: UUID | None = None
    memory_type: Literal["preference", "fact", "decision", "summary"]
    content: StrictStr
    epistemic_class: Literal["user_assertion"]
    source_id: UUID
    source_kind: Literal["user_submission"]
    status: Literal["active", "disabled"]
    version: StrictInt = Field(ge=1)
    created_at: datetime
    updated_at: datetime


class E2MemoryPage(_ContractModel):
    items: tuple[E2MemoryRecord, ...] = Field(max_length=100)
    limit: StrictInt = Field(ge=1, le=100)


class E2ResearchCreateRequest(_ContractModel):
    client_request_id: UUID
    source_url: StrictStr = Field(min_length=1, max_length=2048)
    title: StrictStr = Field(min_length=1, max_length=500)
    excerpt: StrictStr = Field(min_length=1, max_length=10000)
    content_hash: StrictStr = Field(pattern=r"^[a-fA-F0-9]{64}$")
    evidence_locator: dict[str, object] = Field(default_factory=dict)


class E2ResearchRecord(_ContractModel):
    id: UUID
    project_id: UUID
    created_by: UUID
    source_url: StrictStr
    title: StrictStr
    excerpt: StrictStr
    content_hash: StrictStr
    evidence_locator: dict[str, object]
    epistemic_class: Literal["user_assertion"]
    verification_status: Literal["user_supplied_unverified"]
    freshness_status: Literal["unknown"]
    recorded_at: datetime
    created_at: datetime


class E2ResearchPage(_ContractModel):
    items: tuple[E2ResearchRecord, ...] = Field(max_length=100)
    next_offset: StrictInt | None = Field(default=None, ge=0)
    limit: StrictInt = Field(ge=1, le=100)


class E2DocumentUploadRequest(_ContractModel):
    client_request_id: UUID
    filename: StrictStr = Field(min_length=1, max_length=255)
    media_type: StrictStr = Field(min_length=1, max_length=200)
    byte_size: StrictInt = Field(gt=0)
    content_hash: StrictStr = Field(pattern=r"^[a-fA-F0-9]{64}$")


class E2DocumentRecord(_ContractModel):
    id: UUID
    project_id: UUID
    uploaded_by: UUID
    filename: StrictStr
    media_type: StrictStr
    format: Literal["pdf", "docx", "txt", "markdown", "csv", "xlsx"]
    byte_size: StrictInt = Field(gt=0)
    content_hash: StrictStr
    storage_path: StrictStr
    extraction_status: Literal[
        "upload_pending", "queued", "extracting", "indexing", "ready", "failed", "unsupported"
    ]
    ocr_used: Literal[False] = False
    created_at: datetime
    updated_at: datetime


class E2DocumentPage(_ContractModel):
    items: tuple[E2DocumentRecord, ...] = Field(max_length=100)
    next_offset: StrictInt | None = Field(default=None, ge=0)
    limit: StrictInt = Field(ge=1, le=100)


class E2DocumentBlockRecord(_ContractModel):
    id: UUID
    project_id: UUID
    document_id: UUID
    document_version: StrictInt = Field(ge=1)
    block_type: Literal["heading", "paragraph", "table", "cell", "other"]
    block_order: StrictInt = Field(ge=0)
    text_content: StrictStr = Field(min_length=1, max_length=20000)
    locator: dict[str, object]
    extractor: StrictStr
    extractor_version: StrictStr
    ocr_derived: Literal[False] = False
    content_hash: StrictStr
    created_at: datetime


class E2DocumentBlockPage(_ContractModel):
    items: tuple[E2DocumentBlockRecord, ...] = Field(max_length=100)
    next_after_order: StrictInt | None = Field(default=None, ge=0)
    limit: StrictInt = Field(ge=1, le=100)


class E2DocumentUploadResponse(_ContractModel):
    document: E2DocumentRecord
    upload_url: StrictStr
    upload_token: StrictStr
    duplicate: StrictBool


class E2DocumentCompletionResponse(_ContractModel):
    document: E2DocumentRecord
    task: E2TaskRecord
    duplicate: StrictBool
