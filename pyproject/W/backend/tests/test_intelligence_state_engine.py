"""Behavior tests for canonical state patches and proposal decisions."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.intelligence.state import (
    AddFactOperation,
    CorrectFactOperation,
    EvidenceRef,
    ProjectFact,
    ProjectStateView,
    SourceLocator,
    StatePatch,
    StatePatchProposal,
)
from app.intelligence.state_engine import (
    ProposalDigestMismatch,
    StateOperationConflict,
    StateVersionConflict,
    apply_state_patch,
    decide_proposal,
)


def _evidence(project_id):
    return EvidenceRef(
        id=uuid4(),
        project_id=project_id,
        kind="message",
        resource_id=uuid4(),
        locator=SourceLocator(message_position=1),
        quote="The first release must work offline.",
        content_hash="a" * 64,
    )


def _state(project_id, *, version=0, facts=()):
    return ProjectStateView(
        project_id=project_id,
        version=version,
        facts=facts,
    )


def _patch(project_id, version, evidence, operation):
    return StatePatch(
        project_id=project_id,
        base_state_version=version,
        task_id=uuid4(),
        idempotency_key=uuid4(),
        operations=(operation,),
        evidence=(evidence,),
    )


def test_add_fact_advances_version_and_preserves_its_epistemic_class():
    project_id = uuid4()
    evidence = _evidence(project_id)
    operation = AddFactOperation(
        operation="add_fact",
        fact_id=uuid4(),
        category="constraint",
        field_key="offline_support",
        detail="The first release must work offline.",
        epistemic_class="extracted",
        evidence_ids=(evidence.id,),
    )

    updated = apply_state_patch(
        _state(project_id),
        _patch(project_id, 0, evidence, operation),
    )

    assert updated.version == 1
    assert len(updated.facts) == 1
    assert updated.facts[0].epistemic_class == "extracted"
    assert updated.facts[0].status == "current"
    assert updated.facts[0].evidence_ids == (evidence.id,)


def test_correction_supersedes_only_the_target_and_keeps_history():
    project_id = uuid4()
    evidence = _evidence(project_id)
    old_fact = ProjectFact(
        id=uuid4(),
        project_id=project_id,
        category="constraint",
        field_key="offline_support",
        detail="Offline support is optional.",
        epistemic_class="user_stated",
        status="current",
        evidence_ids=(uuid4(),),
        valid_from_version=1,
        entity_version=1,
    )
    unrelated_fact = ProjectFact(
        id=uuid4(),
        project_id=project_id,
        category="goal",
        field_key="launch",
        detail="Launch this year.",
        epistemic_class="user_stated",
        status="current",
        evidence_ids=(uuid4(),),
        valid_from_version=1,
        entity_version=1,
    )
    operation = CorrectFactOperation(
        operation="correct_fact",
        fact_id=uuid4(),
        supersedes_fact_id=old_fact.id,
        category=old_fact.category,
        field_key=old_fact.field_key,
        detail="Offline support is required.",
        epistemic_class="extracted",
        evidence_ids=(evidence.id,),
    )

    updated = apply_state_patch(
        _state(project_id, version=1, facts=(old_fact, unrelated_fact)),
        _patch(project_id, 1, evidence, operation),
    )
    facts = {fact.id: fact for fact in updated.facts}

    assert updated.version == 2
    assert facts[old_fact.id].status == "superseded"
    assert facts[operation.fact_id].supersedes_id == old_fact.id
    assert facts[operation.fact_id].detail == "Offline support is required."
    assert facts[unrelated_fact.id] == unrelated_fact


def test_patch_rejects_stale_version_and_invalid_correction_without_partial_change():
    project_id = uuid4()
    evidence = _evidence(project_id)
    stale_patch = _patch(
        project_id,
        0,
        evidence,
        AddFactOperation(
            operation="add_fact",
            fact_id=uuid4(),
            category="goal",
            field_key="scope",
            detail="Build an app.",
            epistemic_class="extracted",
            evidence_ids=(evidence.id,),
        ),
    )
    with pytest.raises(StateVersionConflict):
        apply_state_patch(_state(project_id, version=1), stale_patch)

    correction = CorrectFactOperation(
        operation="correct_fact",
        fact_id=uuid4(),
        supersedes_fact_id=uuid4(),
        category="constraint",
        field_key="offline_support",
        detail="Offline support is required.",
        epistemic_class="extracted",
        evidence_ids=(evidence.id,),
    )
    current = _state(project_id)
    with pytest.raises(StateOperationConflict, match="current fact"):
        apply_state_patch(
            current,
            _patch(project_id, 0, evidence, correction),
        )
    assert current.version == 0
    assert current.facts == ()


def test_proposal_decision_binds_digest_version_and_keeps_rejection_non_mutating():
    project_id = uuid4()
    evidence = _evidence(project_id)
    proposal = StatePatchProposal(
        proposal_id=uuid4(),
        project_id=project_id,
        base_state_version=0,
        task_id=uuid4(),
        initiated_by=uuid4(),
        author_type="model",
        created_at=datetime.now(timezone.utc),
        operations=(
            AddFactOperation(
                operation="add_fact",
                fact_id=uuid4(),
                category="constraint",
                field_key="offline_support",
                detail="The first release must work offline.",
                epistemic_class="extracted",
                evidence_ids=(evidence.id,),
            ),
        ),
        evidence=(evidence,),
    )
    decided_at = datetime.now(timezone.utc)

    with pytest.raises(ProposalDigestMismatch):
        decide_proposal(
            _state(project_id),
            proposal,
            decision="approve",
            actor_user_id=uuid4(),
            proposal_digest="sha256:" + "0" * 64,
            decided_at=decided_at,
        )
    with pytest.raises(StateVersionConflict):
        decide_proposal(
            _state(project_id, version=1),
            proposal,
            decision="approve",
            actor_user_id=uuid4(),
            proposal_digest=proposal.proposal_digest,
            decided_at=decided_at,
        )

    unchanged, rejection = decide_proposal(
        _state(project_id),
        proposal,
        decision="reject",
        actor_user_id=uuid4(),
        proposal_digest=proposal.proposal_digest,
        decided_at=decided_at,
    )
    assert unchanged.version == 0
    assert unchanged.facts == ()
    assert rejection.decision == "reject"
    assert rejection.resulting_state_version is None

    updated, approval = decide_proposal(
        _state(project_id),
        proposal,
        decision="approve",
        actor_user_id=uuid4(),
        proposal_digest=proposal.proposal_digest,
        decided_at=decided_at,
    )
    assert updated.version == 1
    assert updated.facts[0].epistemic_class == "extracted"
    assert approval.resulting_state_version == 1
