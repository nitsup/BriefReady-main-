"""Document and memory contracts with explicit scope and source locations."""

from typing import Literal
from uuid import UUID

from pydantic import Field, StrictBool, StrictInt, StrictStr, model_validator

from app.intelligence.contracts import _ContractModel
from app.intelligence.state import SourceLocator


class DocumentVersion(_ContractModel):
    """Immutable metadata for one private project document version."""

    document_id: UUID
    project_id: UUID
    version: StrictInt = Field(ge=1)
    uploaded_by: UUID
    filename: StrictStr = Field(min_length=1, max_length=255)
    media_type: StrictStr = Field(min_length=1, max_length=200)
    content_hash: StrictStr = Field(pattern=r"^[a-fA-F0-9]{64}$")
    byte_size: StrictInt = Field(gt=0)
    extraction_status: Literal[
        "pending",
        "queued",
        "extracting",
        "indexing",
        "ready",
        "failed",
        "unsupported",
    ]
    ocr_used: StrictBool | None = None


class DocumentBlock(_ContractModel):
    """Extracted text and exact structural locator for a document version."""

    id: UUID
    document_id: UUID
    document_version: StrictInt = Field(ge=1)
    block_type: Literal["heading", "paragraph", "table", "cell", "other"]
    order: StrictInt = Field(ge=0)
    text: StrictStr = Field(min_length=1, max_length=20000)
    locator: SourceLocator
    extractor: StrictStr = Field(min_length=1, max_length=100)
    extractor_version: StrictStr = Field(min_length=1, max_length=100)
    ocr_derived: StrictBool


MemoryScope = Literal["user", "project", "conversation"]
MemorySource = Literal[
    "user_provided",
    "project_state",
    "approved_decision",
    "document_evidence",
    "conversation_summary",
    "model_inference",
]


class MemoryRecord(_ContractModel):
    """Editable, provenance-aware memory with exactly one declared scope."""

    id: UUID
    scope: MemoryScope
    owner_user_id: UUID
    project_id: UUID | None = None
    conversation_id: UUID | None = None
    memory_type: Literal[
        "preference",
        "fact",
        "decision",
        "summary",
    ]
    content: StrictStr = Field(min_length=1, max_length=4000)
    source: MemorySource
    source_ids: tuple[UUID, ...] = Field(default=(), max_length=100)
    status: Literal["active", "disabled", "deleted"]
    version: StrictInt = Field(ge=1)

    @model_validator(mode="after")
    def memory_scope_is_consistent(self) -> "MemoryRecord":
        if not self.source_ids:
            raise ValueError("Memory records require source references.")
        if self.scope == "user":
            if self.project_id is not None or self.conversation_id is not None:
                raise ValueError("User memory cannot carry project or conversation IDs.")
            if self.source != "user_provided":
                raise ValueError("User memory must be explicitly user-provided.")
        elif self.scope == "project":
            if self.project_id is None or self.conversation_id is not None:
                raise ValueError("Project memory requires only a project ID.")
        elif self.project_id is None or self.conversation_id is None:
            raise ValueError(
                "Conversation memory requires both project and conversation IDs."
            )
        return self


class MemoryRetrievalRequest(_ContractModel):
    """Selective retrieval request; ownership remains repository-enforced."""

    actor_user_id: UUID
    project_id: UUID | None = None
    conversation_id: UUID | None = None
    scopes: tuple[MemoryScope, ...] = Field(min_length=1, max_length=3)
    query: StrictStr = Field(min_length=1, max_length=2000)
    limit: StrictInt = Field(ge=1, le=100)

    @model_validator(mode="after")
    def requested_scopes_have_identity(self) -> "MemoryRetrievalRequest":
        if len(self.scopes) != len(set(self.scopes)):
            raise ValueError("Memory retrieval scopes must be unique.")
        if "project" in self.scopes and self.project_id is None:
            raise ValueError("Project memory retrieval requires a project ID.")
        if "conversation" in self.scopes and (
            self.project_id is None or self.conversation_id is None
        ):
            raise ValueError(
                "Conversation memory retrieval requires project and conversation IDs."
            )
        if self.conversation_id is not None and "conversation" not in self.scopes:
            raise ValueError("A conversation ID requires the conversation scope.")
        return self
