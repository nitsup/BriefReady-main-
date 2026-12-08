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


class ErrorResponse(StrictModel):
    """Consistent API error envelope."""

    error: StrictStr
    detail: StrictStr
