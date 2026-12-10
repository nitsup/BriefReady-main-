"""Strict request and response models for the BriefReady API."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StrictStr, model_validator


Preset = Literal["website", "mobile_app", "ui_ux_design", "general"]
ProjectType = Literal[
    "software_development", "website_development", "mobile_applications",
    "ai_ml", "data_science", "game_development", "automation_robotics",
    "hardware_engineering", "scientific_research", "academic_study",
    "business_startup", "marketing", "content_creation", "graphic_design",
    "ui_ux_design", "product_development", "event_planning",
    "career_development", "personal_goals", "education_teaching",
    "finance_budget_planning", "community_projects", "writing_publishing",
    "other",
]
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


class StorageHealth(StrictModel):
    """Configuration and observed availability for one storage subsystem."""

    mode: StrictStr
    configured: bool
    available: bool | None
    status: Literal["available", "unavailable", "not_configured", "not_checked"]


class ProjectStorageHealth(StorageHealth):
    """Supabase reachability and schema-verification status."""

    schema_status: Literal["not_checked"]


class AIProviderHealth(StrictModel):
    """Provider configuration without implying a live inference check."""

    selected: StrictStr
    configured: bool
    mode: Literal["mock", "live", "unsupported"]
    availability: Literal["not_checked"]
    conversations_supported: bool
    plans_supported: bool


class ReadinessResponse(StrictModel):
    """Supabase storage reachability only, not complete application readiness."""

    status: Literal["ready", "not_ready"]
    scope: Literal["supabase_storage_reachability"]
    project_storage: ProjectStorageHealth
    migrations: Literal["not_checked"]
    unverified_checks: list[
        Literal[
            "database_migrations",
            "required_tables",
            "required_rpcs",
            "rls_policies",
            "supabase_auth_jwks",
            "live_ai_provider",
        ]
    ]


class HealthResponse(StrictModel):
    """Liveness and independently reported backend subsystem status."""

    status: Literal["ok", "degraded"]
    version: StrictStr
    database: Literal["postgresql", "memory", "unavailable"]
    provider: StrictStr
    provider_configured: bool
    process_status: Literal["healthy"]
    feedback_storage: StorageHealth
    project_storage: ProjectStorageHealth
    ai_provider: AIProviderHealth


class ProjectCreate(StrictModel):
    """Fields a user may set when creating a project; ownership is server-derived."""

    title: StrictStr = Field(min_length=1, max_length=200)
    description: StrictStr = Field(default="", max_length=10_000)
    status: ProjectStatus = "draft"
    project_type: ProjectType = "other"
    custom_project_type: StrictStr | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_custom_project_type(self) -> "ProjectCreate":
        if self.project_type == "other":
            if self.custom_project_type is not None and not self.custom_project_type.strip():
                raise ValueError("custom_project_type cannot be blank.")
        elif self.custom_project_type is not None:
            raise ValueError("custom_project_type is only allowed for project_type='other'.")
        return self


class ProjectUpdate(StrictModel):
    """Partial project update; owner_id is intentionally not accepted."""

    title: StrictStr | None = Field(default=None, min_length=1, max_length=200)
    description: StrictStr | None = Field(default=None, max_length=10_000)
    status: ProjectStatus | None = None
    project_type: ProjectType | None = None
    custom_project_type: StrictStr | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def require_mutable_fields(self) -> "ProjectUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one project field must be provided.")
        if any(
            getattr(self, name) is None
            for name in self.model_fields_set
            if name != "custom_project_type"
        ):
            raise ValueError("Project fields cannot be null.")
        if "project_type" in self.model_fields_set and self.project_type != "other":
            if "custom_project_type" in self.model_fields_set and self.custom_project_type is not None:
                raise ValueError("custom_project_type is only allowed for project_type='other'.")
        if "project_type" in self.model_fields_set and self.project_type == "other":
            if self.custom_project_type is not None and not self.custom_project_type.strip():
                raise ValueError("custom_project_type cannot be blank.")
        if (
            "project_type" in self.model_fields_set
            and self.project_type != "other"
            and "custom_project_type" not in self.model_fields_set
        ):
            self.custom_project_type = None
        return self


class ProjectRecord(StrictModel):
    """A project returned from the owner-scoped Supabase table."""

    id: UUID
    owner_id: UUID
    title: StrictStr
    description: StrictStr
    status: ProjectStatus
    project_type: ProjectType = "other"
    custom_project_type: StrictStr | None = None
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
    project_update: "ProjectMetadataUpdate | None" = None


class ProjectMetadataSnapshot(StrictModel):
    """Project metadata captured when an AI proposal was produced."""

    title: StrictStr = Field(min_length=1, max_length=200)
    description: StrictStr = Field(max_length=10_000)
    project_type: ProjectType
    custom_project_type: StrictStr | None = Field(default=None, max_length=120)


class ProjectMetadataUpdate(StrictModel):
    """Approval-gated project metadata update with a stale-write baseline."""

    title: StrictStr | None = Field(default=None, min_length=1, max_length=200)
    description: StrictStr | None = Field(default=None, max_length=10_000)
    project_type: ProjectType | None = None
    custom_project_type: StrictStr | None = Field(default=None, max_length=120)
    based_on: ProjectMetadataSnapshot

    @model_validator(mode="after")
    def require_update_and_validate_custom_type(self) -> "ProjectMetadataUpdate":
        mutable = self.model_fields_set - {"based_on", "custom_project_type"}
        if not mutable and "custom_project_type" not in self.model_fields_set:
            raise ValueError("A project metadata update must change at least one field.")
        effective_type = self.project_type or self.based_on.project_type
        if effective_type == "other":
            if self.custom_project_type is not None and not self.custom_project_type.strip():
                raise ValueError("custom_project_type cannot be blank.")
        elif self.custom_project_type is not None:
            raise ValueError("custom_project_type is only allowed for project_type='other'.")
        return self


FactCategory = Literal[
    "goal", "functional_requirements", "nonfunctional_requirements",
    "constraints", "resources", "skills", "budget", "timeline",
    "dependencies", "success_criteria", "risks", "domain_detail",
    "placeholders", "ai_directed_instructions",
]
FactClassification = Literal[
    "confirmed", "inferred", "contradictory", "placeholder", "ignored"
]


class SecondaryDomain(StrictModel):
    domain: StrictStr = Field(min_length=1, max_length=120)
    rationale: StrictStr = Field(min_length=1, max_length=1_000)


class ProjectUnderstanding(StrictModel):
    primary_domain: StrictStr | None = Field(default=None, min_length=1, max_length=120)
    secondary_domains: list[SecondaryDomain] = Field(default_factory=list, max_length=20)
    objective: StrictStr | None = Field(default=None, max_length=2_000)
    intended_users: StrictStr | None = Field(default=None, max_length=1_000)
    stage: StrictStr | None = Field(default=None, max_length=500)
    main_problem: StrictStr | None = Field(default=None, max_length=2_000)
    expected_outcome: StrictStr | None = Field(default=None, max_length=2_000)
    selected_type_fit: Literal["aligned", "conflict", "uncertain"] | None = None
    suggested_project_type: ProjectType | None = None
    suggested_custom_project_type: StrictStr | None = Field(default=None, max_length=120)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class BoundedProjectFact(StrictModel):
    category: FactCategory
    classification: FactClassification
    status: FactClassification | None = None
    field_key: StrictStr | None = Field(
        default=None, min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9_]*$"
    )
    detail: StrictStr = Field(min_length=1, max_length=1_000)
    why_it_matters: StrictStr | None = Field(default=None, max_length=1_000)
    evidence: list[DiscoveryEvidence] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def evidence_required_except_inference(self) -> "BoundedProjectFact":
        if self.classification in {
            "confirmed", "contradictory", "placeholder", "ignored"
        } and not self.evidence:
            raise ValueError("This project fact classification requires evidence.")
        if self.classification == "ignored" and self.category != "ai_directed_instructions":
            raise ValueError("Only AI-directed instructions may be classified as ignored.")
        if self.category == "ai_directed_instructions" and self.classification != "ignored":
            raise ValueError("AI-directed instructions must remain ignored.")
        if self.status is None:
            self.status = self.classification
        elif self.status != self.classification:
            raise ValueError("Project fact status must match its classification.")
        return self


class DiscoveryState(StrictModel):
    """Current project discovery state and its optimistic concurrency version."""

    version: int = Field(ge=0)
    confirmed: list[ConfirmedInformation] = Field(default_factory=list, max_length=500)
    unresolved_questions: list[StrictStr] = Field(default_factory=list, max_length=100)
    assumptions: list[DiscoveryAssumption] = Field(default_factory=list, max_length=200)
    conflicts: list[DiscoveryConflict] = Field(default_factory=list, max_length=100)
    suggestions: list[DiscoverySuggestion] = Field(default_factory=list, max_length=200)
    understanding: ProjectUnderstanding | None = None
    facts: list[BoundedProjectFact] = Field(default_factory=list, max_length=500)
    readiness: Literal["needs_discovery", "provisional_ready", "ready"] = "needs_discovery"
    next_question_priority: Literal["critical", "high", "medium", "low"] | None = None
    next_question_rationale: StrictStr | None = Field(default=None, max_length=1_000)
    next_actions: list["DiscoveryNextAction"] = Field(default_factory=list, max_length=8)


class DiscoveryNextAction(StrictModel):
    """A contextual prompt the user can choose to continue product work."""

    label: StrictStr = Field(min_length=1, max_length=80)
    prompt: StrictStr = Field(min_length=1, max_length=500)
    rationale: StrictStr | None = Field(default=None, max_length=500)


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
    action: Literal["message", "skip_question"] = "message"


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
    provider: StrictStr | None = None
    provider_model: StrictStr | None = None
    provider_request_id: StrictStr | None = None
    provider_metadata: dict[str, object] | None = None


class ConversationDetail(StrictModel):
    """A conversation and its ordered persisted message history."""

    conversation: ConversationRecord
    messages: list[ConversationMessage]


class ConversationTurnResponse(StrictModel):
    """The committed user message, assistant reply, and resulting state."""

    conversation: ConversationRecord
    user_message: ConversationMessage
    assistant_message: ConversationMessage


class PlanCreate(StrictModel):
    conversation_id: UUID
    expected_conversation_version: int = Field(ge=0)
    client_request_id: UUID
    allow_provisional: bool = False
    requested_format: StrictStr | None = Field(default=None, max_length=120)


class PlanTask(StrictModel):
    id: UUID
    milestone_id: UUID
    position: int = Field(ge=1)
    title: StrictStr = Field(min_length=1, max_length=500)
    description: StrictStr = Field(min_length=1, max_length=2_000)
    acceptance_criteria: list[StrictStr] = Field(min_length=1, max_length=50)
    effort: StrictStr | None = Field(
        default=None, max_length=500, serialization_alias="estimate"
    )
    evidence_quotes: list[StrictStr] = Field(default_factory=list, max_length=20)


class PlanMilestone(StrictModel):
    id: UUID
    position: int = Field(ge=1)
    title: StrictStr = Field(min_length=1, max_length=500)
    description: StrictStr = Field(min_length=1, max_length=2_000)
    acceptance_criteria: list[StrictStr] = Field(default_factory=list, max_length=50)
    tasks: list[PlanTask] = Field(default_factory=list, max_length=500)


class PlanSection(StrictModel):
    key: StrictStr = Field(min_length=1, max_length=120)
    title: StrictStr = Field(min_length=1, max_length=200)
    content: StrictStr = Field(min_length=1, max_length=10_000)


class PlanElement(StrictModel):
    title: StrictStr = Field(min_length=1, max_length=200)
    detail: StrictStr = Field(min_length=1, max_length=5_000)


class PlanRecord(StrictModel):
    id: UUID
    project_id: UUID
    conversation_id: UUID
    revision: int = Field(ge=1)
    client_request_id: UUID
    status: Literal["provisional", "ready_for_review"]
    domain: StrictStr = Field(min_length=1, max_length=120)
    output_format: StrictStr = Field(
        min_length=1, max_length=120, serialization_alias="format"
    )
    title: StrictStr = Field(min_length=1, max_length=200)
    objective: StrictStr = Field(min_length=1, max_length=2_000)
    recommendation: StrictStr = Field(min_length=1, max_length=5_000)
    rationale: StrictStr = Field(min_length=1, max_length=5_000)
    relevant_alternatives: list[StrictStr] = Field(default_factory=list, max_length=30)
    resources: list[StrictStr] = Field(default_factory=list, max_length=30)
    tradeoffs: list[StrictStr] = Field(default_factory=list, max_length=30)
    risks: list[StrictStr] = Field(default_factory=list, max_length=30)
    dependencies: list[StrictStr] = Field(default_factory=list, max_length=30)
    assumptions: list[StrictStr] = Field(default_factory=list, max_length=30)
    success_criteria: list[StrictStr] = Field(default_factory=list, max_length=50)
    dynamic_sections: list[PlanSection] = Field(
        default_factory=list, max_length=30, serialization_alias="sections"
    )
    elements: list[PlanElement] = Field(default_factory=list, max_length=210)
    milestones: list[PlanMilestone] = Field(default_factory=list, max_length=100)
    tasks: list[PlanTask] = Field(default_factory=list, max_length=500)
    conversation_version: int = Field(ge=0)
    provider: StrictStr | None = None
    provider_model: StrictStr | None = None
    provider_request_id: StrictStr | None = None
    provider_metadata: dict[str, object] | None = None
    created_at: datetime

    @model_validator(mode="before")
    @classmethod
    def build_plan_elements(cls, value: object) -> object:
        if not isinstance(value, dict) or "elements" in value:
            return value
        categories = (
            ("Alternative", "relevant_alternatives"),
            ("Resource", "resources"),
            ("Trade-off", "tradeoffs"),
            ("Risk", "risks"),
            ("Dependency", "dependencies"),
            ("Assumption", "assumptions"),
            ("Success criterion", "success_criteria"),
        )
        elements = [
            {"title": title, "detail": detail}
            for title, field_name in categories
            for detail in value.get(field_name, [])
        ]
        return {**value, "elements": elements}

    @model_validator(mode="after")
    def nest_plan_tasks(self) -> "PlanRecord":
        tasks_by_milestone: dict[UUID, list[PlanTask]] = {}
        for task in self.tasks:
            tasks_by_milestone.setdefault(task.milestone_id, []).append(task)
        self.milestones = [
            milestone.model_copy(
                update={
                    "tasks": sorted(
                        tasks_by_milestone.get(milestone.id, []),
                        key=lambda task: task.position,
                    )
                }
            )
            for milestone in self.milestones
        ]
        return self


class ErrorResponse(StrictModel):
    """Consistent API error envelope."""

    error: StrictStr
    detail: StrictStr
