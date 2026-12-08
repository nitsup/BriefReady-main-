"""Strict request and response models for the BriefReady API."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StrictStr, model_validator


Preset = Literal["website", "mobile_app", "ui_ux_design", "general"]
FeedbackType = Literal["issue", "feature_request", "general"]
FeedbackStatus = Literal["new", "reviewed", "planned", "resolved"]
ProjectStatus = Literal["draft", "active", "completed", "archived"]


class StrictModel(BaseModel):
    """Base model that rejects unknown fields and implicit scalar coercion."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AnalyzeRequest(StrictModel):
    """A client request and the product preset used to analyze it."""

    original_text: StrictStr = Field(min_length=1, max_length=20_000)
    preset: Preset = "general"


class ConfirmedRequirement(StrictModel):
    """A specific requirement quoted from the source request."""

    detail: StrictStr = Field(min_length=1)
    quote: StrictStr = Field(min_length=1)
    quote_verified: bool
    start_index: int | None = Field(default=None, ge=0)
    end_index: int | None = Field(default=None, ge=0)


class UnclearPhrase(StrictModel):
    """A vague phrase found in the source request."""

    phrase: StrictStr = Field(min_length=1)
    quote: StrictStr = Field(min_length=1)
    reason: StrictStr = Field(min_length=1)
    quote_verified: bool
    start_index: int | None = Field(default=None, ge=0)
    end_index: int | None = Field(default=None, ge=0)


class ChecklistItem(StrictModel):
    """A confirmed checklist entry or an unresolved decision."""

    item: StrictStr = Field(min_length=1)
    status: Literal["confirmed", "to_be_confirmed"]
    source_quote: StrictStr | None = None


class DraftBrief(StrictModel):
    """Brief content formatted for common communication channels."""

    text: StrictStr
    email_text: StrictStr
    whatsapp_text: StrictStr


class ClientQuestion(StrictModel):
    """A prioritized clarification question with ready-to-send variants."""

    priority: int = Field(ge=1)
    topic: StrictStr = Field(min_length=1)
    question: StrictStr = Field(min_length=1)
    email_text: StrictStr = Field(min_length=1)
    whatsapp_text: StrictStr = Field(min_length=1)


class AnalyzeResponse(StrictModel):
    """Structured analysis of a pasted client request."""

    original_text: StrictStr
    preset: Preset
    confirmed: list[ConfirmedRequirement]
    unclear: list[UnclearPhrase]
    missing: list[StrictStr]
    draft_brief: DraftBrief
    deliverables_checklist: list[ChecklistItem]
    client_questions: list[ClientQuestion]


class FeedbackCreate(StrictModel):
    """Feedback submission payload."""

    name: StrictStr = Field(min_length=1, max_length=120)
    email: EmailStr
    feedback_type: FeedbackType
    message: StrictStr = Field(min_length=1, max_length=10_000)
    page_or_context: StrictStr | None = Field(default=None, max_length=500)


class FeedbackStatusUpdate(StrictModel):
    """Admin feedback status update."""

    status: FeedbackStatus


class FeedbackRecord(StrictModel):
    """Persisted feedback, including administration metadata."""

    id: UUID
    name: StrictStr
    email: EmailStr
    feedback_type: FeedbackType
    message: StrictStr
    page_or_context: StrictStr | None
    created_at: datetime
    status: FeedbackStatus


class HealthResponse(StrictModel):
    """Service and dependency availability."""

    status: Literal["ok", "degraded"]
    version: StrictStr
    database: Literal["postgresql", "memory", "unavailable"]
    provider: StrictStr
    provider_configured: bool


class ProjectCreate(StrictModel):
    """Fields a user may set when creating a project; ownership is server-derived."""

    title: StrictStr = Field(min_length=1, max_length=200)
    description: StrictStr = Field(default="", max_length=10_000)
    status: ProjectStatus = "draft"


class ProjectUpdate(StrictModel):
    """Partial project update; owner_id is intentionally not accepted."""

    title: StrictStr | None = Field(default=None, min_length=1, max_length=200)
    description: StrictStr | None = Field(default=None, max_length=10_000)
    status: ProjectStatus | None = None

    @model_validator(mode="after")
    def require_mutable_fields(self) -> "ProjectUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one project field must be provided.")
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Project fields cannot be null.")
        return self


class ProjectRecord(StrictModel):
    """A project returned from the owner-scoped Supabase table."""

    id: UUID
    owner_id: UUID
    title: StrictStr
    description: StrictStr
    status: ProjectStatus
    created_at: datetime
    updated_at: datetime


class AnalysisRunRecord(StrictModel):
    """Persisted analysis tied to its owning project."""

    id: UUID
    project_id: UUID
    original_text: StrictStr
    preset: Preset
    result: AnalyzeResponse
    created_at: datetime


ConversationStatus = Literal["active", "archived"]
ConversationRole = Literal["user", "assistant"]
SuggestionStatus = Literal["pending", "approved", "rejected"]


class DiscoveryEvidence(StrictModel):
    """A verbatim quote tied to its project or conversation source."""

    source: Literal["conversation_message", "project_description"]
    message_id: UUID | None = None
    project_id: UUID | None = None
    quote: StrictStr = Field(min_length=1, max_length=2_000)

    @model_validator(mode="after")
    def require_source_reference(self) -> "DiscoveryEvidence":
        if self.source == "conversation_message" and (
            self.message_id is None or self.project_id is not None
        ):
            raise ValueError("Conversation evidence must reference one message.")
        if self.source == "project_description" and (
            self.project_id is None or self.message_id is not None
        ):
            raise ValueError("Project-description evidence must reference one project.")
        return self


class ConfirmedInformation(StrictModel):
    """User-stated or user-approved information with explicit provenance."""

    detail: StrictStr = Field(min_length=1, max_length=500)
    confirmation: Literal["user_stated", "user_approved"]
    evidence: list[DiscoveryEvidence] = Field(default_factory=list, max_length=20)
    suggestion_id: UUID | None = None

    @model_validator(mode="after")
    def require_provenance(self) -> "ConfirmedInformation":
        if self.confirmation == "user_stated" and not self.evidence:
            raise ValueError("User-stated information must include source evidence.")
        if self.confirmation == "user_approved" and self.suggestion_id is None:
            raise ValueError("Approved information must reference its suggestion.")
        return self


class DiscoveryAssumption(StrictModel):
    """An explicitly unconfirmed inference, optionally grounded in source quotes."""

    id: UUID
    statement: StrictStr = Field(min_length=1, max_length=500)
    rationale: StrictStr = Field(min_length=1, max_length=1_000)
    evidence: list[DiscoveryEvidence] = Field(default_factory=list, max_length=20)


class DiscoveryConflict(StrictModel):
    """A possible conflict supported by at least two user-provided quotes."""

    id: UUID
    description: StrictStr = Field(min_length=1, max_length=1_000)
    evidence: list[DiscoveryEvidence] = Field(min_length=2, max_length=20)


class DiscoverySuggestion(StrictModel):
    """A model-generated proposal whose status is controlled by the user."""

    id: UUID
    statement: StrictStr = Field(min_length=1, max_length=1_000)
    rationale: StrictStr = Field(min_length=1, max_length=1_000)
    status: SuggestionStatus = "pending"


class DiscoveryState(StrictModel):
    """Current project discovery state and its optimistic concurrency version."""

    version: int = Field(ge=0)
    confirmed: list[ConfirmedInformation] = Field(default_factory=list, max_length=500)
    unresolved_questions: list[StrictStr] = Field(default_factory=list, max_length=100)
    assumptions: list[DiscoveryAssumption] = Field(default_factory=list, max_length=200)
    conflicts: list[DiscoveryConflict] = Field(default_factory=list, max_length=100)
    suggestions: list[DiscoverySuggestion] = Field(default_factory=list, max_length=200)


class ConversationCreate(StrictModel):
    """A project-scoped conversation title; ownership is derived from the JWT."""

    title: StrictStr = Field(default="New conversation", min_length=1, max_length=200)


class ConversationUpdate(StrictModel):
    """Mutable conversation metadata; discovery state is changed only by APIs."""

    title: StrictStr | None = Field(default=None, min_length=1, max_length=200)
    status: ConversationStatus | None = None

    @model_validator(mode="after")
    def require_mutable_fields(self) -> "ConversationUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one conversation field must be provided.")
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Conversation fields cannot be null.")
        return self


class ConversationMessageCreate(StrictModel):
    """A user message with idempotency and expected-state version information."""

    content: StrictStr = Field(min_length=1, max_length=10_000)
    client_request_id: UUID
    expected_version: int = Field(ge=0)


class SuggestionDecisionRequest(StrictModel):
    """An explicit user decision on a pending AI suggestion."""

    status: Literal["approved", "rejected"]
    expected_version: int = Field(ge=0)


class ConversationSummary(StrictModel):
    """Metadata for a project conversation selector."""

    id: UUID
    project_id: UUID
    title: StrictStr
    status: ConversationStatus
    version: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime


class ConversationRecord(ConversationSummary):
    """A conversation including its current structured discovery state."""

    state: DiscoveryState

    @model_validator(mode="after")
    def state_version_matches(self) -> "ConversationRecord":
        if self.state.version != self.version:
            raise ValueError("Conversation and discovery state versions must match.")
        return self


class ConversationMessage(StrictModel):
    """A persisted user or assistant message in one conversation turn."""

    id: UUID
    conversation_id: UUID
    position: int = Field(ge=1)
    role: ConversationRole
    content: StrictStr = Field(min_length=1, max_length=10_000)
    client_request_id: UUID
    state_version: int = Field(ge=1)
    created_at: datetime


class ConversationDetail(StrictModel):
    """A conversation and its ordered persisted message history."""

    conversation: ConversationRecord
    messages: list[ConversationMessage]


class ConversationTurnResponse(StrictModel):
    """The committed user message, assistant reply, and resulting state."""

    conversation: ConversationRecord
    user_message: ConversationMessage
    assistant_message: ConversationMessage


class ErrorResponse(StrictModel):
    """Consistent API error envelope."""

    error: StrictStr
    detail: StrictStr
