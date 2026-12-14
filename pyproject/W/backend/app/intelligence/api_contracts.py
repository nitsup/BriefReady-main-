"""HTTP contracts for implemented E2 project-state and proposal routes."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictInt, StrictStr

from app.intelligence.contracts import _ContractModel
from app.intelligence.state import (
    EvidenceRef,
    ProjectStateView,
    StateOperation,
    StatePatchProposal,
)
from app.schemas import ProjectCreate, ProjectRecord


class StatePatchRequest(_ContractModel):
    """An authenticated project owner patch against an expected state version."""

    base_state_version: StrictInt = Field(ge=0)
    task_id: UUID | None = None
    idempotency_key: UUID
    operations: tuple[StateOperation, ...] = Field(min_length=1, max_length=100)
    evidence: tuple[EvidenceRef, ...] = Field(max_length=500)


class StateChangeRecord(_ContractModel):
    project_id: UUID
    from_version: StrictInt = Field(ge=0)
    to_version: StrictInt = Field(ge=1)
    idempotency_key: UUID
    task_id: UUID | None = None
    actor_user_id: UUID
    patch: dict[str, object]
    created_at: datetime


class StateChangePage(_ContractModel):
    items: tuple[StateChangeRecord, ...] = Field(max_length=100)
    next_after_version: StrictInt | None = Field(default=None, ge=0)
    limit: StrictInt = Field(ge=1, le=100)


class ProjectPage(_ContractModel):
    items: tuple[ProjectRecord, ...] = Field(max_length=100)
    next_offset: StrictInt | None = Field(default=None, ge=0)
    limit: StrictInt = Field(ge=1, le=100)


class E2ProjectCreateRequest(ProjectCreate):
    """Project input with a client request ID for safe retry handling."""

    client_request_id: UUID


class ProposalCreateRequest(_ContractModel):
    """User-authored proposal body; the server supplies actor, time, and digest."""

    proposal_id: UUID
    base_state_version: StrictInt = Field(ge=0)
    task_id: UUID | None = None
    operations: tuple[StateOperation, ...] = Field(min_length=1, max_length=100)
    evidence: tuple[EvidenceRef, ...] = Field(max_length=500)


class ProposalResource(_ContractModel):
    proposal: StatePatchProposal
    status: Literal["pending", "approved", "rejected", "superseded"]


class ProposalPage(_ContractModel):
    items: tuple[ProposalResource, ...] = Field(max_length=100)
    next_offset: StrictInt | None = Field(default=None, ge=0)
    limit: StrictInt = Field(ge=1, le=100)


class ProposalDecisionRequest(_ContractModel):
    decision: Literal["approve", "reject"]
    expected_state_version: StrictInt = Field(ge=0)
    proposal_digest: StrictStr = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    rationale: StrictStr | None = Field(default=None, min_length=1, max_length=4000)


class ProposalDecisionRecord(_ContractModel):
    project_id: UUID
    proposal_id: UUID
    actor_user_id: UUID
    decision: Literal["approve", "reject"]
    rationale: StrictStr | None = Field(default=None, min_length=1, max_length=4000)
    expected_state_version: StrictInt = Field(ge=0)
    proposal_digest: StrictStr = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    resulting_state_version: StrictInt | None = Field(default=None, ge=1)
    decided_at: datetime


class ProposalDecisionResponse(_ContractModel):
    decision: ProposalDecisionRecord
    state: ProjectStateView


class E2ErrorResponse(_ContractModel):
    error: StrictStr
    detail: StrictStr
    current_state_version: StrictInt | None = Field(default=None, ge=0)
