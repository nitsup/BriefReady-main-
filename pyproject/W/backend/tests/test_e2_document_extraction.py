"""Offline tests for deterministic plain-text extraction."""

from uuid import UUID

import pytest

from app.intelligence.document_extraction import (
    DocumentExtractionError,
    extract_plain_text,
)


_DOCUMENT_ID = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")


def test_plain_text_extraction_preserves_lines_and_character_offsets():
    extraction = extract_plain_text(
        document_id=_DOCUMENT_ID,
        document_version=2,
        filename="brief.txt",
        content=b"First requirement.\r\n\r\nSecond line.\n",
        max_bytes=1024,
    )

    assert [block.text for block in extraction.blocks] == [
        "First requirement.",
        "Second line.",
    ]
    assert extraction.blocks[0].locator.line_start == 1
    assert extraction.blocks[0].locator.character_start == 0
    assert extraction.blocks[0].locator.character_end == len("First requirement.")
    assert extraction.blocks[1].locator.line_start == 3
    assert extraction.blocks[1].locator.character_start == len(
        "First requirement.\r\n\r\n"
    )
    assert extraction.trust_level == "untrusted"
    assert extraction.ocr_used is False
    assert extraction.source_content_hash
    assert extraction.output_hash


def test_plain_text_extraction_is_deterministic_for_same_version():
    arguments = {
        "document_id": _DOCUMENT_ID,
        "document_version": 1,
        "filename": "notes.txt",
        "content": "A useful note.".encode(),
        "max_bytes": 100,
    }

    first = extract_plain_text(**arguments)
    second = extract_plain_text(**arguments)

    assert first == second


@pytest.mark.parametrize(
    ("filename", "content", "max_bytes", "message"),
    [
        ("report.pdf", b"%PDF-1.7", 100, "Only plain-text"),
        ("report.txt", b"%PDF-1.7", 100, "binary documents"),
        ("notes.txt", b"\xff", 100, "valid UTF-8"),
        ("notes.txt", b"0123456789", 5, "byte limit"),
        ("notes.txt", b"line\x00break", 100, "control bytes"),
        ("notes.txt", b" \r\n\t", 100, "no extractable text"),
    ],
)
def test_plain_text_extraction_rejects_unsupported_or_unsafe_content(
    filename,
    content,
    max_bytes,
    message,
):
    with pytest.raises(DocumentExtractionError, match=message):
        extract_plain_text(
            document_id=_DOCUMENT_ID,
            document_version=1,
            filename=filename,
            content=content,
            max_bytes=max_bytes,
        )


def test_plain_text_extraction_splits_long_lines_without_losing_offsets():
    text = "a" * 20_005
    extraction = extract_plain_text(
        document_id=_DOCUMENT_ID,
        document_version=1,
        filename="long.txt",
        content=text.encode(),
        max_bytes=30_000,
    )

    assert [len(block.text) for block in extraction.blocks] == [20_000, 5]
    assert extraction.blocks[0].locator.character_start == 0
    assert extraction.blocks[0].locator.character_end == 20_000
    assert extraction.blocks[1].locator.character_start == 20_000
    assert extraction.blocks[1].locator.character_end == len(text)
