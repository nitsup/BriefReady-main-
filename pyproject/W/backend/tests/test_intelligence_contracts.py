"""Focused validation for E2 state, task, usage, and resource contracts."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.intelligence.resources import (
    MemoryRecord,
    MemoryRetrievalRequest,
    SourceLocator,
)
from app.intelligence.state import (
    AddFactOperation,
    EvidenceRef,
    ProposalDecision,
    ProjectFact,
    ProjectStateView,
    SourceLocator,
    StatePatch,
    StatePatchProposal,
)
from app.intelligence.tasks import (
    TaskAttempt,
    TaskCreate,
    DurableTask,
    TaskEvent,
    TaskEventField,
    TaskStatus,
    TaskType,
    validate_task_transition,
)
from app.intelligence.usage import BudgetPolicy, ProviderAttemptUsage


def _evidence(project_id):
    return EvidenceRef(
        id=uuid4(),
        project_id=project_id,
        kind="message",
        resource_id=uuid4(),
        locator=SourceLocator(
            message_position=1,
            character_start=0,
            character_end=10,
        ),
        quote="The first release must work offline.",
        content_hash="a" * 64,
    )


def _add_fact(evidence_id):
    return AddFactOperation(
        operation="add_fact",
        fact_id=uuid4(),
        category="constraint",
        field_key="offline_support",
        detail="The first release must work offline.",
        epistemic_class="user_stated",
        evidence_ids=(evidence_id,),
    )


def _proposal(project_id, evidence, operation, created_at=None):
    return StatePatchProposal(
        proposal_id=uuid4(),
        project_id=project_id,
        base_state_version=3,
        task_id=uuid4(),
        initiated_by=uuid4(),
        author_type="model",
        created_at=created_at or datetime.now(timezone.utc),
        operations=(operation,),
        evidence=(evidence,),
    )


def test_state_patch_rejects_cross_project_or_unreferenced_evidence():
    project_id = uuid4()
    evidence = _evidence(uuid4())
    operation = _add_fact(evidence.id)

    with pytest.raises(ValidationError, match="belong to the patch project"):
        StatePatch(
            project_id=project_id,
            base_state_version=0,
            task_id=uuid4(),
            idempotency_key=uuid4(),
            operations=(operation,),
            evidence=(evidence,),
        )

    same_project_evidence = _evidence(project_id)
    with pytest.raises(ValidationError, match="included in the patch"):
        StatePatch(
            project_id=project_id,
            base_state_version=0,
            task_id=uuid4(),
            idempotency_key=uuid4(),
            operations=(_add_fact(uuid4()),),
            evidence=(same_project_evidence,),
        )


def test_proposal_digest_is_stable_and_approval_binds_version_and_digest():
    project_id = uuid4()
    evidence = _evidence(project_id)
    proposal = _proposal(project_id, evidence, _add_fact(evidence.id))
    duplicate = StatePatchProposal.model_validate(
        proposal.model_dump(mode="json", exclude={"proposal_digest"})
    )

    assert proposal.proposal_digest == duplicate.proposal_digest
    decision = ProposalDecision(
        proposal_id=proposal.proposal_id,
        project_id=project_id,
        decision="approve",
        expected_state_version=proposal.base_state_version,
        proposal_digest=proposal.proposal_digest,
        actor_user_id=uuid4(),
        decided_at=datetime.now(timezone.utc),
        resulting_state_version=4,
    )
    assert decision.proposal_digest == proposal.proposal_digest

    with pytest.raises(ValidationError):
        ProposalDecision(
            proposal_id=proposal.proposal_id,
            project_id=project_id,
            decision="reject",
            expected_state_version=proposal.base_state_version,
            proposal_digest=proposal.proposal_digest,
            actor_user_id=uuid4(),
            decided_at=datetime.now(timezone.utc),
            resulting_state_version=4,
        )


def test_task_transition_and_fencing_metadata_reject_unsafe_resume():
    validate_task_transition(TaskStatus.QUEUED, TaskStatus.RUNNING)
    with pytest.raises(ValueError, match="Invalid task transition"):
        validate_task_transition(TaskStatus.COMPLETED, TaskStatus.RUNNING)

    now = datetime.now(timezone.utc)
    attempt = TaskAttempt(
        task_id=uuid4(),
        attempt_number=1,
        fencing_token=8,
        worker_id=uuid4(),
        status="running",
        lease_expires_at=now + timedelta(seconds=30),
        started_at=now,
    )
    assert attempt.fencing_token == 8
    with pytest.raises(ValidationError, match="expiring lease"):
        TaskAttempt(
            task_id=uuid4(),
            attempt_number=1,
            fencing_token=8,
            worker_id=uuid4(),
            status="running",
            started_at=now,
        )


def test_usage_unknown_is_not_silently_recorded_as_zero():
    policy = BudgetPolicy()
    assert policy.per_user_monthly_usd == 0
    assert policy.global_monthly_usd == 0

    usage = ProviderAttemptUsage(
        task_id=uuid4(),
        attempt_number=1,
        user_id=uuid4(),
        provider="adaption",
        model=None,
        request_id=None,
        status="unknown",
        input_tokens=None,
        output_tokens=None,
        cost_amount=None,
        cost_unit=None,
        observed_at=datetime.now(timezone.utc),
    )
    assert usage.cost_amount is None
    assert usage.input_tokens is None

    with pytest.raises(ValidationError, match="pre-dispatch"):
        ProviderAttemptUsage(
            task_id=uuid4(),
            attempt_number=1,
            user_id=uuid4(),
            provider="adaption",
            status="failed_before_dispatch",
            input_tokens=0,
            observed_at=datetime.now(timezone.utc),
        )


def test_memory_scope_and_user_preference_provenance_are_enforced():
    with pytest.raises(ValidationError, match="explicitly user-provided"):
        MemoryRecord(
            id=uuid4(),
            scope="user",
            owner_user_id=uuid4(),
            memory_type="preference",
            content="Prefers concise responses",
            source="model_inference",
            source_ids=(uuid4(),),
            status="active",
            version=1,
        )

    request = MemoryRetrievalRequest(
        actor_user_id=uuid4(),
        project_id=uuid4(),
        scopes=("project",),
        query="offline requirements",
        limit=10,
    )
    assert request.scopes == ("project",)
    with pytest.raises(ValidationError, match="requires a project ID"):
        MemoryRetrievalRequest(
            actor_user_id=uuid4(),
            scopes=("project",),
            query="requirements",
            limit=10,
        )


def test_document_locator_requires_real_coordinates_and_keeps_page_or_cell():
    with pytest.raises(ValidationError, match="At least one source coordinate"):
        SourceLocator()

    assert SourceLocator(page_number=4).page_number == 4
    with pytest.raises(ValidationError, match="require a sheet name"):
        SourceLocator(cell_range="B2:D4")
    assert SourceLocator(sheet_name="Requirements", cell_range="B2:D4").sheet_name


def test_task_types_use_the_approved_discriminated_vocabulary():
    assert TaskType.ANSWER_DISCOVERY.value == "answer_discovery"
    assert TaskStatus.QUEUED.value == "queued"


def test_plan_and_recommendation_tasks_capture_the_state_version():
    with pytest.raises(ValidationError, match="expected state version"):
        TaskCreate(
            task_type="generate_plan",
            project_id=uuid4(),
            initiating_user_id=uuid4(),
            idempotency_key=uuid4(),
            input_payload_json='{"format":"roadmap"}',
        )

    task = TaskCreate(
        task_type="generate_plan",
        project_id=uuid4(),
        initiating_user_id=uuid4(),
        idempotency_key=uuid4(),
        expected_state_version=5,
        input_payload_json='{"format":"roadmap"}',
    )
    assert task.expected_state_version == 5


def test_durable_task_lease_and_prestart_cancellation_invariants():
    now = datetime.now(timezone.utc)
    cancelled_before_claim = DurableTask(
        id=uuid4(),
        task_type="answer_discovery",
        project_id=uuid4(),
        initiating_user_id=uuid4(),
        idempotency_key=uuid4(),
        request_digest="sha256:" + "b" * 64,
        status="cancelled",
        attempt_number=0,
        next_event_id=2,
        created_at=now,
        updated_at=now,
    )
    assert cancelled_before_claim.status == TaskStatus.CANCELLED

    completed_with_fence = DurableTask(
        id=uuid4(),
        task_type="answer_discovery",
        project_id=uuid4(),
        initiating_user_id=uuid4(),
        idempotency_key=uuid4(),
        request_digest="sha256:" + "b" * 64,
        status="completed",
        attempt_number=1,
        fencing_token=3,
        next_event_id=3,
        created_at=now,
        updated_at=now,
    )
    assert completed_with_fence.fencing_token == 3

    with pytest.raises(ValidationError, match="active worker lease"):
        DurableTask(
            id=uuid4(),
            task_type="answer_discovery",
            project_id=uuid4(),
            initiating_user_id=uuid4(),
            idempotency_key=uuid4(),
            request_digest="sha256:" + "b" * 64,
            status="failed",
            attempt_number=1,
            fencing_token=3,
            lease_owner_id=uuid4(),
            next_event_id=3,
            created_at=now,
            updated_at=now,
        )

    with pytest.raises(ValidationError, match="active fenced lease"):
        DurableTask(
            id=uuid4(),
            task_type="answer_discovery",
            project_id=uuid4(),
            initiating_user_id=uuid4(),
            idempotency_key=uuid4(),
            request_digest="sha256:" + "b" * 64,
            status="running",
            attempt_number=1,
            next_event_id=2,
            created_at=now,
            updated_at=now,
        )


def test_task_event_payload_has_stable_unique_keys():
    fields = (
        TaskEventField(key="pages_processed", value=2),
        TaskEventField(key="pages_total", value=5),
    )
    event = TaskEvent(
        event_id=1,
        task_id=uuid4(),
        project_id=uuid4(),
        event_type="task.document_processing.progress",
        occurred_at=datetime.now(timezone.utc),
        attempt=1,
        stage="extraction",
        payload=fields,
    )
    assert event.payload == fields
    with pytest.raises(ValidationError, match="keys must be unique"):
        TaskEvent(
            event_id=2,
            task_id=event.task_id,
            project_id=event.project_id,
            event_type="task.document_processing.progress",
            occurred_at=datetime.now(timezone.utc),
            attempt=1,
            stage="extraction",
            payload=(
                TaskEventField(key="pages_processed", value=2),
                TaskEventField(key="pages_processed", value=3),
            ),
        )


def test_task_request_digest_is_stable_for_equivalent_json_objects():
    common = {
        "task_type": "answer_discovery",
        "project_id": uuid4(),
        "initiating_user_id": uuid4(),
        "idempotency_key": uuid4(),
    }
    compact = TaskCreate(
        **common,
        input_payload_json='{"message":"Need offline support","priority":1}',
    )
    spaced = TaskCreate(
        **common,
        input_payload_json='{ "priority": 1, "message": "Need offline support" }',
    )

    assert compact.request_digest == spaced.request_digest


def test_project_state_view_rejects_cross_project_or_future_entities():
    project_id = uuid4()
    fact = ProjectFact(
        id=uuid4(),
        project_id=uuid4(),
        category="goal",
        field_key="objective",
        detail="Build an offline-first app",
        epistemic_class="user_stated",
        status="current",
        evidence_ids=(uuid4(),),
        valid_from_version=2,
        entity_version=1,
    )
    with pytest.raises(ValidationError, match="belong to this project"):
        ProjectStateView(project_id=project_id, version=2, facts=(fact,))

    fact = fact.model_copy(update={"project_id": project_id, "valid_from_version": 3})
    with pytest.raises(ValidationError, match="exceed the view version"):
        ProjectStateView(project_id=project_id, version=2, facts=(fact,))


def test_proposal_evidence_locator_is_deeply_immutable():
    evidence = _evidence(uuid4())

    with pytest.raises(ValidationError):
        evidence.locator.page_number = 2
