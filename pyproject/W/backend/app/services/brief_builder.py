"""Deterministic brief analysis and channel-ready output generation."""

import re
from dataclasses import dataclass

from app.schemas import (
    AnalyzeResponse,
    ChecklistItem,
    ClientQuestion,
    ConfirmedRequirement,
    DraftBrief,
    Preset,
    UnclearPhrase,
)
from app.services.ai_analysis import AIAnalysisDraft
from app.services.quote_verifier import verify_quote


@dataclass(frozen=True)
class VagueTerm:
    phrase: str
    reason: str


VAGUE_TERMS = (
    VagueTerm("modern", "The visual style is subjective; ask for references or specific attributes."),
    VagueTerm("simple", "The expected level of detail and functionality is not defined."),
    VagueTerm("quickly", "No measurable delivery date or milestone is specified."),
    VagueTerm("ASAP", "The priority is stated without a specific deadline."),
    VagueTerm("user-friendly", "The intended users and usability success criteria are unspecified."),
    VagueTerm("intuitive", "The expected user behavior or usability criteria are unspecified."),
    VagueTerm("beautiful", "The visual direction is subjective and needs references or criteria."),
    VagueTerm("easy", "The intended user and measurable ease-of-use criteria are unclear."),
)

MISSING_BY_PRESET: dict[Preset, list[str]] = {
    "website": [
        "Pages and page hierarchy",
        "Content and copy ownership",
        "Budget or budget range",
        "Deadline and milestones",
        "Acceptance criteria",
        "Required integrations and functionality",
    ],
    "mobile_app": [
        "Platforms and target devices",
        "Screens and user flows",
        "Content and data ownership",
        "Budget or budget range",
        "Deadline and milestones",
        "Acceptance criteria",
    ],
    "ui_ux_design": [
        "Screens and user flows in scope",
        "Target users and research inputs",
        "Design deliverables and handoff format",
        "Budget or budget range",
        "Deadline and milestones",
        "Acceptance criteria",
    ],
    "general": [
        "Scope and required deliverables",
        "Content or asset ownership",
        "Budget or budget range",
        "Deadline and milestones",
        "Acceptance criteria",
    ],
}

_EXPLICIT_ACTION = re.compile(
    r"\b(?:must|need(?:s)?|want(?:s)?|should|please|build|create|design|include|deliver|"
    r"provide|implement|develop|add|make|ensure|support|require(?:s)?)\b",
    re.IGNORECASE,
)
_UNSPECIFIED_PLACEHOLDER = re.compile(r"\b(?:something|anything|whatever)\b", re.IGNORECASE)
_DECISION_EVIDENCE: dict[str, re.Pattern[str]] = {
    "Pages and page hierarchy": re.compile(
        r"\b(?:pages?\s*(?:are|include|:)|site\s*map|page hierarchy|site structure)\b",
        re.IGNORECASE,
    ),
    "Content and copy ownership": re.compile(
        r"\b(?:provide|supply|write|own|manage)\b.{0,40}\b(?:content|copy|assets)\b|"
        r"\b(?:content|copy|assets)\b.{0,30}\b(?:provided|supplied|written|owned)\b",
        re.IGNORECASE,
    ),
    "Budget or budget range": re.compile(
        r"[$€£]\s?\d|\b\d[\d,.]*\s?(?:USD|CAD|EUR|GBP)\b|"
        r"\bbudget\s*(?:is|of|:|=)\s*\d",
        re.IGNORECASE,
    ),
    "Deadline and milestones": re.compile(
        r"\b(?:within \d+ (?:days?|weeks?|months?)|(?:deadline|due date|deliver by)\s*"
        r"(?:is|:|by)?\s*(?:20\d{2}-\d{2}-\d{2}|"
        r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
        r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
        r"Dec(?:ember)?)\s+\d{1,2}(?:,?\s+20\d{2})?))\b|"
        r"\b(?:20\d{2}-\d{2}-\d{2}|(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|"
        r"May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|"
        r"Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2}(?:,?\s+20\d{2})?)\b",
        re.IGNORECASE,
    ),
    "Acceptance criteria": re.compile(
        r"\b(?:acceptance criteria|success criteria|definition of done)\b",
        re.IGNORECASE,
    ),
    "Required integrations and functionality": re.compile(
        r"\b(?:integrations?|API|payment gateway|CRM|analytics)\b",
        re.IGNORECASE,
    ),
    "Platforms and target devices": re.compile(
        r"\b(?:iOS|Android|iPhone|iPad|cross[- ]platform|target devices?)\b",
        re.IGNORECASE,
    ),
    "Screens and user flows": re.compile(r"\b(?:screens?|user flows?|flows?)\b", re.IGNORECASE),
    "Content and data ownership": re.compile(
        r"\b(?:provide|supply|own|manage)\b.{0,40}\b(?:content|data)\b|"
        r"\b(?:content|data)\b.{0,30}\b(?:provided|supplied|owned)\b",
        re.IGNORECASE,
    ),
    "Screens and user flows in scope": re.compile(
        r"\b(?:screens?|user flows?|flows?)\b", re.IGNORECASE
    ),
    "Target users and research inputs": re.compile(
        r"\b(?:target users?|user research|audience|personas?)\b", re.IGNORECASE
    ),
    "Design deliverables and handoff format": re.compile(
        r"\b(?:design deliverables?|handoff|Figma|prototype|design files?)\b",
        re.IGNORECASE,
    ),
    "Scope and required deliverables": re.compile(
        r"\b(?:scope|deliverables?|in scope|out of scope)\b", re.IGNORECASE
    ),
    "Content or asset ownership": re.compile(
        r"\b(?:provide|supply|own|manage)\b.{0,40}\b(?:content|assets?)\b|"
        r"\b(?:content|assets?)\b.{0,30}\b(?:provided|supplied|owned)\b",
        re.IGNORECASE,
    ),
}


def _sentences(text: str) -> list[str]:
    """Split prose into source-preserving sentence or line fragments."""
    fragments = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [fragment.strip() for fragment in fragments if fragment.strip()]


def _analyze_confirmed(text: str) -> list[ConfirmedRequirement]:
    """Keep only source fragments containing explicit action/constraint language."""
    confirmed: list[ConfirmedRequirement] = []
    for sentence in _sentences(text):
        if not _EXPLICIT_ACTION.search(sentence) or _UNSPECIFIED_PLACEHOLDER.search(sentence):
            continue
        match = verify_quote(text, sentence)
        confirmed.append(
            ConfirmedRequirement(
                detail=sentence,
                quote=sentence,
                quote_verified=match.verified,
                start_index=match.start_index,
                end_index=match.end_index,
            )
        )
    return confirmed


def _analyze_unclear(text: str) -> list[UnclearPhrase]:
    """Find known vague terms and preserve their exact occurrence in the request."""
    unclear: list[UnclearPhrase] = []
    for term in VAGUE_TERMS:
        match = re.search(rf"\b{re.escape(term.phrase)}\b", text, re.IGNORECASE)
        if match is None:
            continue
        quote = text[match.start():match.end()]
        span = verify_quote(text, quote)
        unclear.append(
            UnclearPhrase(
                phrase=quote,
                quote=quote,
                reason=term.reason,
                quote_verified=span.verified,
                start_index=span.start_index,
                end_index=span.end_index,
            )
        )
    return unclear


def _find_missing_decisions(text: str, preset: Preset) -> list[str]:
    """Keep preset-specific decisions that the request has not stated."""
    return [
        decision
        for decision in MISSING_BY_PRESET[preset]
        if not _DECISION_EVIDENCE[decision].search(text)
    ]


def _question_for(missing_item: str, preset: Preset) -> str:
    """Turn a missing decision label into a neutral, sendable question."""
    question_templates = {
        "Pages and page hierarchy": "Which pages should the website include, and how should they be organized?",
        "Content and copy ownership": "Who will provide and approve the content and copy?",
        "Budget or budget range": "What budget or budget range should we plan around?",
        "Deadline and milestones": "What is the target deadline, and are there milestone dates?",
        "Acceptance criteria": "What measurable criteria will define successful completion?",
        "Required integrations and functionality": "Which integrations and specific functionality are required?",
        "Platforms and target devices": "Which platforms and devices should the app support?",
        "Screens and user flows": "Which screens and user flows are in scope?",
        "Content and data ownership": "Who will provide and own the content and data?",
        "Screens and user flows in scope": "Which screens and user flows should the design cover?",
        "Target users and research inputs": "Who are the target users, and what research or user insights are available?",
        "Design deliverables and handoff format": "Which design deliverables and handoff format do you need?",
        "Scope and required deliverables": "What scope and final deliverables should this project include?",
        "Content or asset ownership": "Who will provide the content, assets, and approvals?",
    }
    return question_templates.get(
        missing_item,
        f"For this {preset.replace('_', ' ')} project, could you clarify {missing_item.lower()}?",
    )


def _assemble_analysis(
    original_text: str,
    preset: Preset,
    confirmed: list[ConfirmedRequirement],
    unclear: list[UnclearPhrase],
    missing: list[str],
) -> AnalyzeResponse:
    """Build user-facing output using only independently verified requirements."""
    confirmed_lines = [
        f"- {item.detail} (source: “{item.quote}”)"
        for item in confirmed
        if item.quote_verified
    ]
    unresolved_lines = [f"- {item}: To be confirmed" for item in missing]
    text = (
        f"Project preset: {preset.replace('_', ' ')}\n"
        "Confirmed requirements:\n"
        + ("\n".join(confirmed_lines) if confirmed_lines else "- To be confirmed")
        + "\nUnresolved decisions:\n"
        + "\n".join(unresolved_lines)
    )
    email_text = (
        "Subject: Project brief for confirmation\n\n"
        "Hello,\n\n"
        f"{text}\n\n"
        "Please confirm or clarify the unresolved decisions.\n"
    )
    whatsapp_text = (
        f"Hi! Here is the draft {preset.replace('_', ' ')} brief:\n"
        + "\n".join(confirmed_lines or ["- To be confirmed"])
        + "\n\nTo be confirmed:\n"
        + "\n".join(missing)
        + "\nCould you clarify these points?"
    )
    checklist = [
        ChecklistItem(
            item=requirement.detail,
            status="confirmed",
            source_quote=requirement.quote,
        )
        for requirement in confirmed
        if requirement.quote_verified
    ]
    checklist.extend(
        ChecklistItem(item=f"{item}: To be confirmed", status="to_be_confirmed")
        for item in missing
    )
    questions = [
        ClientQuestion(
            priority=index,
            topic=missing_item,
            question=question,
            email_text=f"Could you please clarify {question[0].lower() + question[1:]}",
            whatsapp_text=question,
        )
        for index, missing_item in enumerate(missing, start=1)
        for question in [_question_for(missing_item, preset)]
    ]
    return AnalyzeResponse(
        original_text=original_text,
        preset=preset,
        confirmed=confirmed,
        unclear=unclear,
        missing=missing,
        draft_brief=DraftBrief(text=text, email_text=email_text, whatsapp_text=whatsapp_text),
        deliverables_checklist=checklist,
        client_questions=questions,
    )


def build_analysis(original_text: str, preset: Preset) -> AnalyzeResponse:
    """Build the deterministic fallback from source-grounded facts only."""
    return _assemble_analysis(
        original_text,
        preset,
        _analyze_confirmed(original_text),
        _analyze_unclear(original_text),
        _find_missing_decisions(original_text, preset),
    )


def build_analysis_from_ai(
    original_text: str,
    preset: Preset,
    draft: AIAnalysisDraft,
) -> AnalyzeResponse:
    """Build an analysis from AI proposals after verifying all source provenance."""
    confirmed: list[ConfirmedRequirement] = []
    for item in draft.confirmed:
        detail_match = verify_quote(original_text, item.detail)
        quote_match = verify_quote(original_text, item.quote)
        detail_supported = verify_quote(item.quote, item.detail).verified
        verified = detail_match.verified and quote_match.verified and detail_supported
        confirmed.append(
            ConfirmedRequirement(
                detail=item.detail,
                quote=item.quote,
                quote_verified=verified,
                start_index=quote_match.start_index if verified else None,
                end_index=quote_match.end_index if verified else None,
            )
        )

    unclear: list[UnclearPhrase] = []
    for item in draft.unclear:
        phrase_match = verify_quote(original_text, item.phrase)
        quote_match = verify_quote(original_text, item.quote)
        phrase_supported = verify_quote(item.quote, item.phrase).verified
        verified = phrase_match.verified and quote_match.verified and phrase_supported
        unclear.append(
            UnclearPhrase(
                phrase=item.phrase,
                quote=item.quote,
                reason=item.reason,
                quote_verified=verified,
                start_index=quote_match.start_index if verified else None,
                end_index=quote_match.end_index if verified else None,
            )
        )

    return _assemble_analysis(
        original_text,
        preset,
        confirmed,
        unclear,
        list(dict.fromkeys(draft.missing)),
    )
