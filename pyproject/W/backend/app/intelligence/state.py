"""Typed contracts for canonical project state and immutable proposals."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StrictInt, StrictStr, computed_field, model_validator

from app.intelligence.contracts import _ContractModel


class EvidenceRef(_ContractModel):
    """A project-scoped, content-addressed source locator."""

    id: UUID
    project_id: UUID
    kind: Literal[
        "message",
        "project_description",
        "document",
        "external_source",
    ]
    resource_id: UUID
    resource_version: StrictInt | None = Field(default=None, ge=1)
    locator: "SourceLocator"
    quote: StrictStr = Field(min_length=1, max_length=10000)
    content_hash: StrictStr = Field(pattern=r"^[a-fA-F0-9]{64}$")

    @model_validator(mode="after")
    def supported_evidence_coordinates(self) -> "EvidenceRef":
        if (
            self.kind in {"message", "project_description"}
            and self.resource_version is not None
        ):
            raise ValueError("E2 message and project-description evidence is immutable.")
        if self.kind == "message" and self.locator.message_position is None:
            raise ValueError("E2 message evidence requires its message position.")
        return self


class SourceLocator(_ContractModel):
    """Immutable source coordinates; absent coordinates are never fabricated."""

    page_number: StrictInt | None = Field(default=None, ge=1)
    message_position: StrictInt | None = Field(default=None, ge=1)
    section_heading: StrictStr | None = Field(default=None, max_length=500)
    paragraph_index: StrictInt | None = Field(default=None, ge=0)
    table_index: StrictInt | None = Field(default=None, ge=0)
    sheet_name: StrictStr | None = Field(default=None, max_length=255)
    cell_range: StrictStr | None = Field(default=None, max_length=100)
    line_start: StrictInt | None = Field(default=None, ge=1)
    line_end: StrictInt | None = Field(default=None, ge=1)
    character_start: StrictInt | None = Field(default=None, ge=0)
    character_end: StrictInt | None = Field(default=None, ge=0)
    block_id: UUID | None = None

    @model_validator(mode="after")
    def locator_is_meaningful(self) -> "SourceLocator":
        if not any(
            getattr(self, name) is not None
            for name in (
                "page_number",
                "message_position",
                "section_heading",
                "paragraph_index",
                "table_index",
                "sheet_name",
                "cell_range",
                "line_start",
                "character_start",
                "block_id",
            )
        ):
            raise ValueError("At least one source coordinate is required.")
        if (self.sheet_name is None) != (self.cell_range is None):
            raise ValueError("Spreadsheet cell ranges require a sheet name.")
        if (self.line_start is None) != (self.line_end is None):
            raise ValueError("Line start and end must be supplied together.")
        if self.line_start is not None and self.line_end < self.line_start:
            raise ValueError("Line end cannot precede line start.")
        if (self.character_start is None) != (self.character_end is None):
            raise ValueError("Character offsets must be supplied together.")
        if (
            self.character_start is not None
            and self.character_end is not None
            and self.character_end < self.character_start
        ):
            raise ValueError("Character end cannot precede character start.")
        return self


EvidenceRef.model_rebuild()


EpistemicClass = Literal[
    "user_stated",
    "extracted",
    "inferred",
    "assumption",
    "placeholder",
    "contradictory",
    "ignored",
]


class AddFactOperation(_ContractModel):
    operation: Literal["add_fact"]
    fact_id: UUID
    category: StrictStr = Field(min_length=1, max_length=100)
    field_key: StrictStr = Field(min_length=1, max_length=150)
    detail: StrictStr = Field(min_length=1, max_length=4000)
    epistemic_class: EpistemicClass
    evidence_ids: tuple[UUID, ...] = Field(min_length=1, max_length=50)


class CorrectFactOperation(_ContractModel):
    operation: Literal["correct_fact"]
    fact_id: UUID
    supersedes_fact_id: UUID
    category: StrictStr = Field(min_length=1, max_length=100)
    field_key: StrictStr = Field(min_length=1, max_length=150)
    detail: StrictStr = Field(min_length=1, max_length=4000)
    epistemic_class: EpistemicClass
    evidence_ids: tuple[UUID, ...] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def cannot_supersede_self(self) -> "CorrectFactOperation":
        if self.fact_id == self.supersedes_fact_id:
            raise ValueError("A correction must create a new fact identity.")
        return self


class OpenQuestionOperation(_ContractModel):
    operation: Literal["open_question"]
    question_id: UUID
    question: StrictStr = Field(min_length=1, max_length=2000)
    why_it_matters: StrictStr = Field(min_length=1, max_length=2000)
    priority: StrictInt = Field(ge=1, le=5)
    evidence_ids: tuple[UUID, ...] = Field(default=(), max_length=50)


class ResolveQuestionOperation(_ContractModel):
    operation: Literal["resolve_question"]
    question_id: UUID
    resolution: Literal["answered", "skipped", "resolved"]
    evidence_ids: tuple[UUID, ...] = Field(default=(), max_length=50)


class RecordConflictOperation(_ContractModel):
    operation: Literal["record_conflict"]
    conflict_id: UUID
    description: StrictStr = Field(min_length=1, max_length=2000)
    affected_fact_ids: tuple[UUID, ...] = Field(min_length=2, max_length=50)
    evidence_ids: tuple[UUID, ...] = Field(min_length=2, max_length=100)


class CreateRecommendationOperation(_ContractModel):
    operation: Literal["create_recommendation"]
    recommendation_id: UUID
    title: StrictStr = Field(min_length=1, max_length=200)
    recommendation: StrictStr = Field(min_length=1, max_length=4000)
    rationale: StrictStr = Field(min_length=1, max_length=4000)
    alternatives: tuple[StrictStr, ...] = Field(default=(), max_length=20)
    tradeoffs: tuple[StrictStr, ...] = Field(default=(), max_length=20)
    evidence_ids: tuple[UUID, ...] = Field(default=(), max_length=100)


class ProjectFact(_ContractModel):
    """Versioned fact projection with epistemic class and evidence links."""

    id: UUID
    project_id: UUID
    category: StrictStr = Field(min_length=1, max_length=100)
    field_key: StrictStr = Field(min_length=1, max_length=150)
    detail: StrictStr = Field(min_length=1, max_length=4000)
    epistemic_class: EpistemicClass
    status: Literal["current", "superseded", "rejected"]
    evidence_ids: tuple[UUID, ...] = Field(min_length=1, max_length=50)
    valid_from_version: StrictInt = Field(ge=1)
    entity_version: StrictInt = Field(ge=1)
    supersedes_id: UUID | None = None

    @model_validator(mode="after")
    def fact_version_is_consistent(self) -> "ProjectFact":
        if self.supersedes_id == self.id:
            raise ValueError("A fact cannot supersede itself.")
        return self


class ProjectQuestion(_ContractModel):
    id: UUID
    project_id: UUID
    question: StrictStr = Field(min_length=1, max_length=2000)
    why_it_matters: StrictStr = Field(min_length=1, max_length=2000)
    priority: StrictInt = Field(ge=1, le=5)
    status: Literal["open", "answered", "skipped", "resolved"]
    evidence_ids: tuple[UUID, ...] = Field(default=(), max_length=50)
    created_version: StrictInt = Field(ge=1)
    entity_version: StrictInt = Field(ge=1)


class ProjectConflict(_ContractModel):
    id: UUID
    project_id: UUID
    description: StrictStr = Field(min_length=1, max_length=2000)
    affected_fact_ids: tuple[UUID, ...] = Field(min_length=2, max_length=50)
    evidence_ids: tuple[UUID, ...] = Field(min_length=2, max_length=100)
    status: Literal["open", "resolved", "dismissed"]
    resolution: StrictStr | None = Field(default=None, max_length=2000)
    created_version: StrictInt = Field(ge=1)
    entity_version: StrictInt = Field(ge=1)

    @model_validator(mode="after")
    def resolution_matches_status(self) -> "ProjectConflict":
        if self.status == "resolved" and not self.resolution:
            raise ValueError("A resolved conflict requires its resolution.")
        return self


class ProjectRecommendation(_ContractModel):
    id: UUID
    project_id: UUID
    title: StrictStr = Field(min_length=1, max_length=200)
    recommendation: StrictStr = Field(min_length=1, max_length=4000)
    rationale: StrictStr = Field(min_length=1, max_length=4000)
    alternatives: tuple[StrictStr, ...] = Field(default=(), max_length=20)
    tradeoffs: tuple[StrictStr, ...] = Field(default=(), max_length=20)
    evidence_ids: tuple[UUID, ...] = Field(default=(), max_length=100)
    status: Literal["pending", "accepted", "rejected", "superseded"]
    source_state_version: StrictInt = Field(ge=0)
    entity_version: StrictInt = Field(ge=1)


class ProjectDecision(_ContractModel):
    id: UUID
    project_id: UUID
    actor_user_id: UUID
    choice: StrictStr = Field(min_length=1, max_length=2000)
    rationale: StrictStr | None = Field(default=None, min_length=1, max_length=4000)
    proposal_id: UUID
    evidence_ids: tuple[UUID, ...] = Field(default=(), max_length=100)
    approved_at: datetime
    state_version: StrictInt = Field(ge=1)

    @model_validator(mode="after")
    def approval_time_is_aware(self) -> "ProjectDecision":
        if self.approved_at.tzinfo is None or self.approved_at.utcoffset() is None:
            raise ValueError("Decision timestamps must include a timezone.")
        return self


class ProjectStateView(_ContractModel):
    """Read projection of normalized entities at one canonical state version."""

    project_id: UUID
    version: StrictInt = Field(ge=0)
    schema_version: Literal[1] = 1
    facts: tuple[ProjectFact, ...] = Field(default=(), max_length=1000)
    questions: tuple[ProjectQuestion, ...] = Field(default=(), max_length=500)
    conflicts: tuple[ProjectConflict, ...] = Field(default=(), max_length=250)
    recommendations: tuple[ProjectRecommendation, ...] = Field(
        default=(), max_length=500
    )
    decisions: tuple[ProjectDecision, ...] = Field(default=(), max_length=500)

    @model_validator(mode="after")
    def entities_match_project_and_version(self) -> "ProjectStateView":
        entities = (
            *self.facts,
            *self.questions,
            *self.conflicts,
            *self.recommendations,
            *self.decisions,
        )
        if any(entity.project_id != self.project_id for entity in entities):
            raise ValueError("Every state entity must belong to this project.")
        for entity in entities:
            if isinstance(entity, ProjectFact):
                entity_version = entity.valid_from_version
            elif isinstance(entity, (ProjectQuestion, ProjectConflict)):
                entity_version = entity.created_version
            elif isinstance(entity, ProjectRecommendation):
                entity_version = entity.source_state_version
            else:
                entity_version = entity.state_version
            if entity_version > self.version:
                raise ValueError("State entity version cannot exceed the view version.")
            if getattr(entity, "entity_version", entity_version) > self.version:
                raise ValueError("Entity version cannot exceed the view version.")
        for collection in (
            self.facts,
            self.questions,
            self.conflicts,
            self.recommendations,
            self.decisions,
        ):
            ids = [entity.id for entity in collection]
            if len(ids) != len(set(ids)):
                raise ValueError("Entity IDs must be unique within each collection.")
        return self


StateOperation = Annotated[
    AddFactOperation
    | CorrectFactOperation
    | OpenQuestionOperation
    | ResolveQuestionOperation
    | RecordConflictOperation
    | CreateRecommendationOperation,
    Field(discriminator="operation"),
]


def _validate_project_evidence(
    project_id: UUID,
    evidence: tuple[EvidenceRef, ...],
    operations: tuple[StateOperation, ...],
) -> None:
    evidence_by_id = {item.id: item for item in evidence}
    if len(evidence_by_id) != len(evidence):
        raise ValueError("Evidence IDs must be unique within a patch.")
    if any(item.project_id != project_id for item in evidence):
        raise ValueError("Evidence must belong to the patch project.")
    referenced_ids = {
        evidence_id
        for operation in operations
        for evidence_id in operation.evidence_ids
    }
    if not referenced_ids.issubset(evidence_by_id):
        raise ValueError("Every operation evidence ID must be included in the patch.")


class StatePatch(_ContractModel):
    """Small, typed set of proposed operations against a known state version."""

    project_id: UUID
    base_state_version: StrictInt = Field(ge=0)
    task_id: UUID | None = None
    idempotency_key: UUID
    operations: tuple[StateOperation, ...] = Field(min_length=1, max_length=100)
    evidence: tuple[EvidenceRef, ...] = Field(max_length=500)

    @model_validator(mode="after")
    def evidence_is_project_scoped(self) -> "StatePatch":
        _validate_project_evidence(self.project_id, self.evidence, self.operations)
        return self


class StatePatchProposal(_ContractModel):
    """Immutable proposal body whose digest binds operations and evidence."""

    proposal_id: UUID
    project_id: UUID
    base_state_version: StrictInt = Field(ge=0)
    task_id: UUID | None = None
    initiated_by: UUID
    author_type: Literal["model", "user", "system"]
    created_at: datetime
    operations: tuple[StateOperation, ...] = Field(min_length=1, max_length=100)
    evidence: tuple[EvidenceRef, ...] = Field(max_length=500)

    @model_validator(mode="after")
    def proposal_has_consistent_evidence(self) -> "StatePatchProposal":
        _validate_project_evidence(self.project_id, self.evidence, self.operations)
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("Proposal timestamps must include a timezone.")
        return self

    @computed_field
    @property
    def proposal_digest(self) -> str:
        body = self.model_dump(mode="json", exclude={"proposal_digest"})
        encoded = json.dumps(
            body,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


class ProposalDecision(_ContractModel):
    """Decision bound to the exact proposal digest and reviewed base version."""

    proposal_id: UUID
    project_id: UUID
    decision: Literal["approve", "reject"]
    expected_state_version: StrictInt = Field(ge=0)
    proposal_digest: StrictStr = Field(pattern=r"^sha256:[a-f0-9]{64}$")
    actor_user_id: UUID
    decided_at: datetime
    resulting_state_version: StrictInt | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def decision_metadata_is_consistent(self) -> "ProposalDecision":
        if self.decided_at.tzinfo is None or self.decided_at.utcoffset() is None:
            raise ValueError("Decision timestamps must include a timezone.")
        if self.decision == "reject" and self.resulting_state_version is not None:
            raise ValueError("A rejected proposal cannot have an applied state version.")
        if (
            self.resulting_state_version is not None
            and self.resulting_state_version <= self.expected_state_version
        ):
            raise ValueError("An applied proposal must advance the state version.")
        return self
