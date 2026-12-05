"""Deterministic source-quote verification and source-span lookup."""

import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class QuoteMatch:
    """Verification result and half-open source character span."""

    verified: bool
    start_index: int | None = None
    end_index: int | None = None


def _normalized_with_source_indices(value: str) -> tuple[str, list[int]]:
    """Case-fold text, collapse whitespace, and normalize punctuation to spaces."""
    normalized: list[str] = []
    source_indices: list[int] = []
    pending_space = False
    for source_index, character in enumerate(value):
        folded = character.casefold()
        for folded_character in folded:
            category = unicodedata.category(folded_character)
            if folded_character.isspace() or category.startswith("P"):
                pending_space = bool(normalized)
                continue
            if pending_space:
                normalized.append(" ")
                source_indices.append(source_index)
                pending_space = False
            normalized.append(folded_character)
            source_indices.append(source_index)
    if normalized and normalized[-1] == " ":
        normalized.pop()
        source_indices.pop()
    return "".join(normalized), source_indices


def verify_quote(original_text: str, quote: str) -> QuoteMatch:
    """Verify a normalized contiguous quote and return its exact source span."""
    if not quote.strip():
        return QuoteMatch(verified=False)

    normalized_source, source_indices = _normalized_with_source_indices(original_text)
    normalized_quote, _ = _normalized_with_source_indices(quote)
    if not normalized_quote:
        return QuoteMatch(verified=False)
    start = normalized_source.find(normalized_quote)
    if start < 0:
        return QuoteMatch(verified=False)
    end = start + len(normalized_quote)
    end_index = source_indices[end - 1] + 1
    if quote.rstrip()[-1:] in ".!?;:":
        while end_index < len(original_text) and unicodedata.category(
            original_text[end_index]
        ).startswith("P"):
            end_index += 1
    return QuoteMatch(
        verified=True,
        start_index=source_indices[start],
        end_index=end_index,
    )
