"""Merge validated AI drafts into provenance-preserving discovery state."""

from uuid import UUID, uuid4

from app.schemas import (
    ConversationMessage,
    ConfirmedInformation,
    DiscoveryAssumption,
    DiscoveryConflict,
    DiscoveryEvidence,
    DiscoveryState,
    DiscoverySuggestion,
    ProjectRecord,
    ProjectUnderstanding,
    SecondaryDomain,
    BoundedProjectFact,
)
from app.services.ai_discovery import AIDiscoveryTurn
from app.services.ai_provider import AIProviderUpstreamError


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
    fact_keys = {(item.category, item.detail.casefold()) for item in facts}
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
        if (item.category, item.detail.casefold()) in fact_keys:
            continue
        try:
            facts.append(BoundedProjectFact(
                category=item.category,
                classification=item.classification,
                detail=item.detail,
                evidence=evidence,
            ))
            fact_keys.add((item.category, item.detail.casefold()))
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
    )
