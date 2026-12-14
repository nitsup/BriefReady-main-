"""Canonical project-state patch and proposal decision behavior."""

from datetime import datetime
from hmac import compare_digest
from uuid import NAMESPACE_URL, UUID, uuid5

from app.intelligence.state import (
    AddFactOperation,
    CorrectFactOperation,
    CreateRecommendationOperation,
    OpenQuestionOperation,
    ProjectConflict,
    ProjectFact,
    ProjectQuestion,
    ProjectRecommendation,
    ProjectStateView,
    ProposalDecision,
    RecordConflictOperation,
    ResolveQuestionOperation,
    StatePatch,
    StatePatchProposal,
)


class StateVersionConflict(ValueError):
    """Raised when a patch or proposal targets a stale project-state version."""


class ProposalDigestMismatch(ValueError):
    """Raised when a decision does not bind to the immutable proposal body."""


class StateOperationConflict(ValueError):
    """Raised when a patch operation is invalid against the current entities."""


def _entity_ids(state: ProjectStateView) -> set[UUID]:
    return {
        entity.id
        for collection in (
            state.facts,
            state.questions,
            state.conflicts,
            state.recommendations,
            state.decisions,
        )
        for entity in collection
    }


def apply_state_patch(
    current: ProjectStateView,
    patch: StatePatch,
) -> ProjectStateView:
    """Apply validated operations to a new state projection without mutating input.

    The caller must enforce project authorization and persist the returned state,
    audit record, and version change in one database transaction.
    """
    if current.project_id != patch.project_id:
        raise StateOperationConflict("Patch project does not match current state.")
    if current.version != patch.base_state_version:
        raise StateVersionConflict("Project state changed; reload before applying.")

    next_version = current.version + 1
    facts = {item.id: item for item in current.facts}
    questions = {item.id: item for item in current.questions}
    conflicts = {item.id: item for item in current.conflicts}
    recommendations = {item.id: item for item in current.recommendations}
    evidence_by_id = {item.id: item for item in patch.evidence}
    known_ids = _entity_ids(current)

    for operation in patch.operations:
        if isinstance(operation, AddFactOperation):
            if operation.fact_id in known_ids:
                raise StateOperationConflict("Fact ID already exists.")
            facts[operation.fact_id] = ProjectFact(
                id=operation.fact_id,
                project_id=current.project_id,
                category=operation.category,
                field_key=operation.field_key,
                detail=operation.detail,
                epistemic_class=operation.epistemic_class,
                status="current",
                evidence_ids=operation.evidence_ids,
                valid_from_version=next_version,
                entity_version=1,
            )
            known_ids.add(operation.fact_id)
        elif isinstance(operation, CorrectFactOperation):
            previous = facts.get(operation.supersedes_fact_id)
            if (
                previous is None
                or previous.status != "current"
                or previous.category != operation.category
                or previous.field_key != operation.field_key
            ):
                raise StateOperationConflict(
                    "Correction must target a current fact with the same field."
                )
            if operation.fact_id in known_ids:
                raise StateOperationConflict("Replacement fact ID already exists.")
            facts[previous.id] = previous.model_copy(
                update={
                    "status": "superseded",
                    "entity_version": previous.entity_version + 1,
                }
            )
            facts[operation.fact_id] = ProjectFact(
                id=operation.fact_id,
                project_id=current.project_id,
                category=operation.category,
                field_key=operation.field_key,
                detail=operation.detail,
                epistemic_class=operation.epistemic_class,
                status="current",
                evidence_ids=operation.evidence_ids,
                valid_from_version=next_version,
                entity_version=1,
                supersedes_id=previous.id,
            )
            known_ids.add(operation.fact_id)
        elif isinstance(operation, OpenQuestionOperation):
            if operation.question_id in known_ids:
                raise StateOperationConflict("Question ID already exists.")
            questions[operation.question_id] = ProjectQuestion(
                id=operation.question_id,
                project_id=current.project_id,
                question=operation.question,
                why_it_matters=operation.why_it_matters,
                priority=operation.priority,
                status="open",
                evidence_ids=operation.evidence_ids,
                created_version=next_version,
                entity_version=1,
            )
            known_ids.add(operation.question_id)
        elif isinstance(operation, ResolveQuestionOperation):
            question = questions.get(operation.question_id)
            if question is None or question.status != "open":
                raise StateOperationConflict("Only an open question can be resolved.")
            evidence_ids = tuple(
                dict.fromkeys((*question.evidence_ids, *operation.evidence_ids))
            )
            questions[operation.question_id] = question.model_copy(
                update={
                    "status": operation.resolution,
                    "evidence_ids": evidence_ids,
                    "entity_version": question.entity_version + 1,
                }
            )
        elif isinstance(operation, RecordConflictOperation):
            if operation.conflict_id in known_ids:
                raise StateOperationConflict("Conflict ID already exists.")
            if len(set(operation.affected_fact_ids)) != len(operation.affected_fact_ids):
                raise StateOperationConflict("Conflict fact IDs must be unique.")
            if any(
                fact_id not in facts
                or facts[fact_id].status != "current"
                for fact_id in operation.affected_fact_ids
            ):
                raise StateOperationConflict(
                    "Conflict must reference current project facts."
                )
            if any(evidence_id not in evidence_by_id for evidence_id in operation.evidence_ids):
                raise StateOperationConflict("Conflict evidence is missing from the patch.")
            conflicts[operation.conflict_id] = ProjectConflict(
                id=operation.conflict_id,
                project_id=current.project_id,
                description=operation.description,
                affected_fact_ids=operation.affected_fact_ids,
                evidence_ids=operation.evidence_ids,
                status="open",
                created_version=next_version,
                entity_version=1,
            )
            known_ids.add(operation.conflict_id)
        elif isinstance(operation, CreateRecommendationOperation):
            if operation.recommendation_id in known_ids:
                raise StateOperationConflict("Recommendation ID already exists.")
            recommendations[operation.recommendation_id] = ProjectRecommendation(
                id=operation.recommendation_id,
                project_id=current.project_id,
                title=operation.title,
                recommendation=operation.recommendation,
                rationale=operation.rationale,
                alternatives=operation.alternatives,
                tradeoffs=operation.tradeoffs,
                evidence_ids=operation.evidence_ids,
                status="pending",
                source_state_version=current.version,
                entity_version=1,
            )
            known_ids.add(operation.recommendation_id)
        else:
            raise StateOperationConflict("Unsupported state operation.")

    return ProjectStateView(
        project_id=current.project_id,
        version=next_version,
        schema_version=current.schema_version,
        facts=tuple(facts.values()),
        questions=tuple(questions.values()),
        conflicts=tuple(conflicts.values()),
        recommendations=tuple(recommendations.values()),
        decisions=current.decisions,
    )


def decide_proposal(
    current: ProjectStateView,
    proposal: StatePatchProposal,
    *,
    decision: str,
    actor_user_id: UUID,
    proposal_digest: str,
    decided_at: datetime,
) -> tuple[ProjectStateView, ProposalDecision]:
    """Apply or reject the exact proposal reviewed at its recorded base version."""
    if not compare_digest(proposal.proposal_digest, proposal_digest):
        raise ProposalDigestMismatch("Proposal body changed; review it again.")
    if current.project_id != proposal.project_id:
        raise StateOperationConflict("Proposal project does not match current state.")
    if current.version != proposal.base_state_version:
        raise StateVersionConflict("Proposal is stale; reload the current state.")
    if decision not in {"approve", "reject"}:
        raise ValueError("Proposal decision must be approve or reject.")

    resulting_state = current
    resulting_version = None
    if decision == "approve":
        patch = StatePatch(
            project_id=proposal.project_id,
            base_state_version=proposal.base_state_version,
            task_id=proposal.task_id,
            idempotency_key=uuid5(
                NAMESPACE_URL,
                f"briefready:proposal:{proposal.proposal_id}",
            ),
            operations=proposal.operations,
            evidence=proposal.evidence,
        )
        resulting_state = apply_state_patch(current, patch)
        resulting_version = resulting_state.version

    decision_record = ProposalDecision(
        proposal_id=proposal.proposal_id,
        project_id=proposal.project_id,
        decision=decision,
        expected_state_version=proposal.base_state_version,
        proposal_digest=proposal.proposal_digest,
        actor_user_id=actor_user_id,
        decided_at=decided_at,
        resulting_state_version=resulting_version,
    )
    return resulting_state, decision_record
