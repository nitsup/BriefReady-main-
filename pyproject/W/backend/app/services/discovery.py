"""Merge validated AI drafts into provenance-preserving discovery state."""

import re
from uuid import UUID, uuid4

from app.schemas import (
    ConversationMessage,
    ConfirmedInformation,
    DiscoveryAssumption,
    DiscoveryConflict,
    DiscoveryEvidence,
    DiscoveryNextAction,
    DiscoveryState,
    DiscoverySuggestion,
    ProjectRecord,
    ProjectUnderstanding,
    ProjectMetadataSnapshot,
    ProjectMetadataUpdate,
    SecondaryDomain,
    BoundedProjectFact,
)
from app.services.ai_discovery import AIDiscoveryTurn
from app.services.ai_provider import AIProviderUpstreamError


def _normalized_detail(value: str) -> str:
    return re.sub(r"[\W_]+", " ", value.casefold(), flags=re.UNICODE).strip()


def build_discovery_update(
    current: DiscoveryState,
    draft: AIDiscoveryTurn,
    messages: list[ConversationMessage],
    project: ProjectRecord,
    user_message_id: UUID,
    user_content: str,
    next_version: int,
) -> tuple[str, DiscoveryState]:
    """Verify AI provenance and produce the next version of project state."""
    user_sources = [
        (message.id, message.content)
        for message in messages
        if message.role == "user"
    ]
    user_sources.append((user_message_id, user_content))

    def evidence_for(quote: str) -> DiscoveryEvidence:
        for message_id, content in reversed(user_sources):
            if quote in content:
                return DiscoveryEvidence(
                    source="conversation_message",
                    message_id=message_id,
                    quote=quote,
                )
        if quote in project.description:
            return DiscoveryEvidence(
                source="project_description",
                project_id=project.id,
                quote=quote,
            )
        raise AIProviderUpstreamError(
            "The AI provider returned a source quote that was not in project context."
        )

    confirmed = list(current.confirmed)
    confirmed_keys = {
        (
            item.detail.casefold(),
            item.confirmation,
            item.suggestion_id,
            tuple((source.message_id, source.quote) for source in item.evidence),
        )
        for item in confirmed
    }
    for item in draft.confirmed:
        fact = ConfirmedInformation(
            detail=item.detail,
            confirmation="user_stated",
            evidence=[evidence_for(item.quote)],
        )
        key = (
            fact.detail.casefold(),
            fact.confirmation,
            fact.suggestion_id,
            tuple((source.message_id, source.quote) for source in fact.evidence),
        )
        if key not in confirmed_keys:
            confirmed.append(fact)
            confirmed_keys.add(key)

    assumptions = list(current.assumptions)
    assumption_keys = {item.statement.casefold() for item in assumptions}
    for item in draft.assumptions:
        if item.statement.casefold() in assumption_keys:
            continue
        evidence = []
        for quote in item.evidence_quotes:
            try:
                evidence.append(evidence_for(quote))
            except AIProviderUpstreamError:
                continue
        assumptions.append(
            DiscoveryAssumption(
                id=uuid4(),
                statement=item.statement,
                rationale=item.rationale,
                evidence=evidence,
            )
        )
        assumption_keys.add(item.statement.casefold())

    conflicts = list(current.conflicts)
    conflict_keys = {item.description.casefold() for item in conflicts}
    for item in draft.conflicts:
        if item.description.casefold() in conflict_keys:
            continue
        evidence = []
        for quote in item.evidence_quotes:
            try:
                source = evidence_for(quote)
            except AIProviderUpstreamError:
                continue
            if source not in evidence:
                evidence.append(source)
        if len(evidence) >= 2:
            conflicts.append(
                DiscoveryConflict(
                    id=uuid4(),
                    description=item.description,
                    evidence=evidence,
                )
            )
            conflict_keys.add(item.description.casefold())

    suggestions = list(current.suggestions)
    suggestion_keys = {item.statement.casefold() for item in suggestions}
    for item in draft.suggestions:
        if item.statement.casefold() in suggestion_keys:
            continue
        suggestions.append(
            DiscoverySuggestion(
                id=uuid4(),
                statement=item.statement,
                rationale=item.rationale,
                status="pending",
            )
        )
        suggestion_keys.add(item.statement.casefold())

    if draft.project_update is not None:
        update = draft.project_update
        proposal = ProjectMetadataUpdate(
            title=update.title,
            description=update.description,
            project_type=update.project_type,
            custom_project_type=update.custom_project_type,
            based_on=ProjectMetadataSnapshot(
                title=project.title,
                description=project.description,
                project_type=project.project_type,
                custom_project_type=project.custom_project_type,
            ),
        )
        key = update.statement.casefold()
        if key not in suggestion_keys:
            suggestions.append(
                DiscoverySuggestion(
                    id=uuid4(),
                    statement=update.statement,
                    rationale=update.rationale,
                    status="pending",
                    project_update=proposal,
                )
            )
            suggestion_keys.add(key)

    questions = list(dict.fromkeys(draft.unresolved_questions))
    if draft.next_question and draft.next_question not in questions:
        questions.insert(0, draft.next_question)

    response = draft.response.strip()
    assistant_content = (
        f"{response}\n\n{draft.next_question}" if draft.next_question else response
    )
    if not assistant_content:
        raise AIProviderUpstreamError("The AI provider returned an empty reply.")

    ai_understanding = draft.understanding
    understanding_updates = {
        name: getattr(ai_understanding, name)
        for name in (
            "primary_domain",
            "objective",
            "intended_users",
            "stage",
            "main_problem",
            "expected_outcome",
            "selected_type_fit",
            "suggested_project_type",
            "suggested_custom_project_type",
        )
        if getattr(ai_understanding, name) is not None
    }
    understanding_updates.update(
        {
            name: [] if name == "secondary_domains" else None
            for name in ai_understanding.clear_fields
        }
    )
    if ai_understanding.secondary_domains:
        understanding_updates["secondary_domains"] = [
            SecondaryDomain.model_validate(item.model_dump())
            for item in ai_understanding.secondary_domains
        ]
    if ai_understanding.confidence > 0:
        understanding_updates["confidence"] = ai_understanding.confidence
    understanding = (
        ProjectUnderstanding.model_validate(
            {
                **current.understanding.model_dump(),
                **understanding_updates,
            }
        )
        if current.understanding is not None
        else ProjectUnderstanding.model_validate(understanding_updates)
        if understanding_updates
        else None
    )

    facts = list(current.facts)
    fact_keys: dict[tuple[str, str], int] = {}
    for index, item in enumerate(facts):
        key = (
            item.category,
            item.field_key or _normalized_detail(item.detail),
        )
        fact_keys.setdefault(key, index)
    for item in draft.facts:
        evidence = []
        for quote in item.evidence_quotes:
            try:
                evidence.append(evidence_for(quote))
            except AIProviderUpstreamError:
                continue
        if item.classification in {
            "confirmed", "contradictory", "placeholder", "ignored"
        } and not evidence:
            continue
        fact_key = item.field_key or _normalized_detail(item.detail)
        key = (item.category, fact_key)
        existing_index = fact_keys.get(key)
        if existing_index is not None:
            existing = facts[existing_index]
            merged_evidence = list(existing.evidence)
            for source in evidence:
                if source not in merged_evidence:
                    merged_evidence.append(source)
            if (
                _normalized_detail(existing.detail) != _normalized_detail(item.detail)
                and item.classification == "confirmed"
                and evidence
            ):
                facts[existing_index] = BoundedProjectFact(
                    category=item.category,
                    classification=item.classification,
                    field_key=item.field_key or existing.field_key,
                    detail=item.detail,
                    why_it_matters=item.why_it_matters,
                    evidence=merged_evidence,
                )
            elif merged_evidence != existing.evidence:
                facts[existing_index] = existing.model_copy(
                    update={"evidence": merged_evidence}
                )
            continue
        try:
            facts.append(BoundedProjectFact(
                category=item.category,
                classification=item.classification,
                field_key=item.field_key,
                detail=item.detail,
                why_it_matters=item.why_it_matters,
                evidence=evidence,
            ))
            fact_keys[key] = len(facts) - 1
        except (ValueError, TypeError):
            continue

    return assistant_content, DiscoveryState(
        version=next_version,
        confirmed=confirmed,
        unresolved_questions=questions,
        assumptions=assumptions,
        conflicts=conflicts,
        suggestions=suggestions,
        understanding=understanding,
        facts=facts,
        readiness=draft.readiness,
        next_question_priority=draft.next_question_priority,
        next_question_rationale=draft.next_question_rationale,
        next_actions=[
            DiscoveryNextAction.model_validate(item.model_dump())
            for item in draft.next_actions
        ],
    )
