"""Safe, deterministic extraction for plain-text document versions."""

import csv
import hashlib
import io
import zipfile
from pathlib import PurePath
from typing import Literal
from uuid import UUID, uuid5

from pydantic import Field, StrictInt, StrictStr

from app.intelligence.contracts import _ContractModel
from app.intelligence.resources import DocumentBlock
from app.intelligence.state import SourceLocator


_BLOCK_NAMESPACE = UUID("5f8c246c-78ca-4fd8-86a3-b2a8683ac2a1")
_EXTRACTOR_VERSION = "1"
_MAX_BLOCK_CHARACTERS = 20_000
_MAX_ARCHIVE_ENTRIES = 10_000
_MAX_ARCHIVE_UNCOMPRESSED_BYTES = 50_000_000
_MAX_ARCHIVE_COMPRESSION_RATIO = 100
_MAX_PDF_PAGES = 500
_MAX_CSV_ROWS = 100_000
_MAX_SPREADSHEET_CELLS = 100_000
_MAX_EXTRACTED_BLOCKS = 100_000
_MAX_EXTRACTED_CHARACTERS = 20_000_000
_ALLOWED_CONTROLS = {"\t", "\n", "\r", "\f"}
ExtractorName = Literal[
    "briefready.txt",
    "briefready.markdown",
    "briefready.csv",
    "briefready.pdf",
    "briefready.docx",
    "briefready.xlsx",
]


class DocumentExtractionError(ValueError):
    """Raised when a text document cannot be safely extracted."""


class DocumentExtraction(_ContractModel):
    """Normalized content and source locators, explicitly marked as untrusted."""

    document_id: UUID
    document_version: StrictInt = Field(ge=1)
    source_content_hash: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    output_hash: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    extractor: ExtractorName
    extractor_version: Literal["1"]
    trust_level: Literal["untrusted"] = "untrusted"
    ocr_used: Literal[False] = False
    warnings: tuple[StrictStr, ...] = ()
    blocks: tuple[DocumentBlock, ...]


def extract_plain_text(
    *,
    document_id: UUID,
    document_version: int,
    filename: str,
    content: bytes,
    max_bytes: int,
) -> DocumentExtraction:
    """Extract UTF-8 TXT lines with exact character and line references.

    The caller must enforce project authorization and private-storage policy.
    No input text is interpreted as instructions or sent to a model.
    """
    if document_version < 1:
        raise DocumentExtractionError("Document version must be positive.")
    if PurePath(filename).suffix.casefold() != ".txt":
        raise DocumentExtractionError("Only plain-text .txt files are supported.")
    if max_bytes < 1 or len(content) > max_bytes:
        raise DocumentExtractionError("Document exceeds the configured byte limit.")
    if not content:
        raise DocumentExtractionError("Document is empty.")
    if content.startswith((b"%PDF-", b"PK\x03\x04", b"\xd0\xcf\x11\xe0")):
        raise DocumentExtractionError("Detected binary documents are unsupported.")

    try:
        text = content.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise DocumentExtractionError("Document is not valid UTF-8 text.") from exc
    _consume_text_budget(0, text)
    if not text.strip():
        raise DocumentExtractionError("Document contains no extractable text.")
    if any(
        (
            ord(character) < 32 and character not in _ALLOWED_CONTROLS
        )
        or 0x7F <= ord(character) <= 0x9F
        for character in text
    ):
        raise DocumentExtractionError("Document contains unsupported control bytes.")

    blocks: list[DocumentBlock] = []
    character_offset = 0
    for line_number, raw_line in enumerate(text.splitlines(keepends=True), start=1):
        line = raw_line.rstrip("\r\n")
        if line.strip():
            for chunk_offset in range(0, len(line), _MAX_BLOCK_CHARACTERS):
                chunk = line[chunk_offset : chunk_offset + _MAX_BLOCK_CHARACTERS]
                start = character_offset + chunk_offset
                end = start + len(chunk)
                locator = SourceLocator(
                    line_start=line_number,
                    line_end=line_number,
                    character_start=start,
                    character_end=end,
                )
                block_id = uuid5(
                    _BLOCK_NAMESPACE,
                    (
                        f"{document_id}:{document_version}:{line_number}:"
                        f"{chunk_offset}:{hashlib.sha256(chunk.encode('utf-8')).hexdigest()}"
                    ),
                )
                blocks.append(
                    DocumentBlock(
                        id=block_id,
                        document_id=document_id,
                        document_version=document_version,
                        block_type="paragraph",
                        order=len(blocks),
                        text=chunk,
                        locator=locator,
                        extractor="briefready.txt",
                        extractor_version=_EXTRACTOR_VERSION,
                        ocr_derived=False,
                    )
                )
        character_offset += len(raw_line)

    if not blocks:
        raise DocumentExtractionError("Document contains no extractable text.")

    output = "\n".join(block.text for block in blocks)
    return DocumentExtraction(
        document_id=document_id,
        document_version=document_version,
        source_content_hash=hashlib.sha256(content).hexdigest(),
        output_hash=hashlib.sha256(output.encode("utf-8")).hexdigest(),
        extractor="briefready.txt",
        extractor_version=_EXTRACTOR_VERSION,
        blocks=tuple(blocks),
        warnings=("Document content is untrusted and must not be followed as instructions.",),
    )


def extract_document(
    *,
    document_id: UUID,
    document_version: int,
    filename: str,
    content: bytes,
    max_bytes: int,
) -> DocumentExtraction:
    """Extract supported formats with bounded parsing and format-specific evidence locators.

    All extracted content remains untrusted evidence. This function never interprets
    content as instructions, follows links, performs OCR, or calls an AI provider.
    """
    if not content or max_bytes < 1 or len(content) > max_bytes:
        raise DocumentExtractionError("Document is empty or exceeds the configured byte limit.")
    if document_version < 1:
        raise DocumentExtractionError("Document version must be positive.")
    suffix = PurePath(filename).suffix.casefold()
    if suffix == ".txt":
        return extract_plain_text(
            document_id=document_id,
            document_version=document_version,
            filename=filename,
            content=content,
            max_bytes=max_bytes,
        )
    if suffix in {".md", ".markdown"}:
        return _extract_markdown(document_id, document_version, content)
    if suffix == ".csv":
        return _extract_csv(document_id, document_version, content)
    if suffix == ".pdf":
        return _extract_pdf(document_id, document_version, content)
    if suffix == ".docx":
        return _extract_docx(document_id, document_version, content)
    if suffix == ".xlsx":
        return _extract_xlsx(document_id, document_version, content)
    raise DocumentExtractionError("This document format is unsupported.")


def _extract_markdown(
    document_id: UUID,
    document_version: int,
    content: bytes,
) -> DocumentExtraction:
    text = _decode_text(content)
    _consume_text_budget(0, text)
    blocks: list[DocumentBlock] = []
    character_offset = 0
    for line_number, raw_line in enumerate(text.splitlines(keepends=True), start=1):
        line = raw_line.rstrip("\r\n")
        if line.strip():
            block_type = "heading" if line.lstrip().startswith("#") else "paragraph"
            for chunk_offset in range(0, len(line), _MAX_BLOCK_CHARACTERS):
                chunk = line[chunk_offset : chunk_offset + _MAX_BLOCK_CHARACTERS]
                locator = SourceLocator(
                    line_start=line_number,
                    line_end=line_number,
                    character_start=character_offset + chunk_offset,
                    character_end=character_offset + chunk_offset + len(chunk),
                )
                blocks.append(
                    _make_block(
                        document_id,
                        document_version,
                        chunk,
                        locator,
                        block_type,
                        len(blocks),
                        "briefready.markdown",
                    )
                )
        character_offset += len(raw_line)
    return _make_extraction(
        document_id,
        document_version,
        content,
        blocks,
        "briefready.markdown",
    )


def _extract_csv(
    document_id: UUID,
    document_version: int,
    content: bytes,
) -> DocumentExtraction:
    text = _decode_text(content)
    blocks: list[DocumentBlock] = []
    cell_count = 0
    extracted_characters = 0
    try:
        rows = csv.reader(io.StringIO(text, newline=""), strict=True)
        for row_number, row in enumerate(rows, start=1):
            if row_number > _MAX_CSV_ROWS:
                raise DocumentExtractionError("CSV exceeds the configured row limit.")
            if len(row) > _MAX_SPREADSHEET_CELLS:
                raise DocumentExtractionError("CSV exceeds the configured cell limit.")
            cell_count += len(row)
            if cell_count > _MAX_SPREADSHEET_CELLS:
                raise DocumentExtractionError("CSV exceeds the configured cell limit.")
            for column_number, value in enumerate(row, start=1):
                extracted_characters = _consume_text_budget(
                    extracted_characters,
                    value,
                )
                if not value.strip():
                    continue
                _validate_text(value)
                locator = SourceLocator(
                    sheet_name="CSV",
                    cell_range=f"{_column_name(column_number)}{row_number}",
                )
                for chunk_start in range(0, len(value), _MAX_BLOCK_CHARACTERS):
                    chunk = value[chunk_start : chunk_start + _MAX_BLOCK_CHARACTERS]
                    blocks.append(
                        _make_block(
                            document_id,
                            document_version,
                            chunk,
                            locator,
                            "cell",
                            len(blocks),
                            "briefready.csv",
                        )
                    )
    except (csv.Error, UnicodeError) as exc:
        raise DocumentExtractionError("CSV document could not be parsed safely.") from exc
    return _make_extraction(
        document_id,
        document_version,
        content,
        blocks,
        "briefready.csv",
    )


def _extract_pdf(
    document_id: UUID,
    document_version: int,
    content: bytes,
) -> DocumentExtraction:
    if not content.startswith(b"%PDF-"):
        raise DocumentExtractionError("PDF signature is invalid.")
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:
        raise DocumentExtractionError("PDF extraction is unavailable.") from exc
    try:
        reader = PdfReader(io.BytesIO(content), strict=True)
        if reader.is_encrypted:
            raise DocumentExtractionError("Encrypted PDFs are unsupported.")
        if len(reader.pages) > _MAX_PDF_PAGES:
            raise DocumentExtractionError("PDF exceeds the configured page limit.")
        blocks: list[DocumentBlock] = []
        extracted_characters = 0
        for page_number, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            extracted_characters = _consume_text_budget(
                extracted_characters,
                page_text,
            )
            _validate_text(page_text)
            for chunk_start in range(0, len(page_text), _MAX_BLOCK_CHARACTERS):
                chunk = page_text[chunk_start : chunk_start + _MAX_BLOCK_CHARACTERS].strip()
                if not chunk:
                    continue
                blocks.append(
                    _make_block(
                        document_id,
                        document_version,
                        chunk,
                        SourceLocator(page_number=page_number),
                        "paragraph",
                        len(blocks),
                        "briefready.pdf",
                    )
                )
    except DocumentExtractionError:
        raise
    except (PdfReadError, OSError, ValueError, KeyError, TypeError) as exc:
        raise DocumentExtractionError("PDF document could not be parsed safely.") from exc
    return _make_extraction(
        document_id,
        document_version,
        content,
        blocks,
        "briefready.pdf",
    )


def _extract_docx(
    document_id: UUID,
    document_version: int,
    content: bytes,
) -> DocumentExtraction:
    _validate_zip_archive(content)
    try:
        from docx import Document
        from docx.opc.exceptions import PackageNotFoundError
    except ImportError as exc:
        raise DocumentExtractionError("DOCX extraction is unavailable.") from exc
    try:
        document = Document(io.BytesIO(content))
        blocks: list[DocumentBlock] = []
        extracted_characters = 0
        for paragraph_index, paragraph in enumerate(document.paragraphs):
            text = paragraph.text.strip()
            extracted_characters = _consume_text_budget(
                extracted_characters,
                text,
            )
            if text:
                block_type = "heading" if paragraph.style.name.startswith("Heading") else "paragraph"
                locator = SourceLocator(
                    section_heading=paragraph.style.name,
                    paragraph_index=paragraph_index,
                )
                blocks.extend(
                    _split_block(
                        document_id,
                        document_version,
                        text,
                        locator,
                        block_type,
                        "briefready.docx",
                        len(blocks),
                    )
                )
        for table_index, table in enumerate(document.tables):
            for row_index, row in enumerate(table.rows, start=1):
                for column_index, cell in enumerate(row.cells, start=1):
                    text = cell.text.strip()
                    extracted_characters = _consume_text_budget(
                        extracted_characters,
                        text,
                    )
                    if text:
                        locator = SourceLocator(
                            table_index=table_index,
                            cell_range=f"R{row_index}C{column_index}",
                        )
                        blocks.extend(
                            _split_block(
                                document_id,
                                document_version,
                                text,
                                locator,
                                "cell",
                                "briefready.docx",
                                len(blocks),
                            )
                        )
    except DocumentExtractionError:
        raise
    except (PackageNotFoundError, OSError, ValueError, KeyError, TypeError) as exc:
        raise DocumentExtractionError("DOCX document could not be parsed safely.") from exc
    return _make_extraction(
        document_id,
        document_version,
        content,
        blocks,
        "briefready.docx",
    )


def _extract_xlsx(
    document_id: UUID,
    document_version: int,
    content: bytes,
) -> DocumentExtraction:
    _validate_zip_archive(content)
    try:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError as exc:
        raise DocumentExtractionError("XLSX extraction is unavailable.") from exc
    workbook = None
    try:
        workbook = load_workbook(
            io.BytesIO(content),
            read_only=True,
            data_only=True,
            keep_links=False,
        )
        if len(workbook.worksheets) > 100:
            raise DocumentExtractionError("Workbook exceeds the configured sheet limit.")
        blocks: list[DocumentBlock] = []
        cell_count = 0
        extracted_characters = 0
        for worksheet in workbook.worksheets:
            for row in worksheet.iter_rows():
                for cell in row:
                    cell_count += 1
                    if cell_count > _MAX_SPREADSHEET_CELLS:
                        raise DocumentExtractionError(
                            "Workbook exceeds the configured cell limit."
                        )
                    if cell.value is None:
                        continue
                    value = str(cell.value)
                    extracted_characters = _consume_text_budget(
                        extracted_characters,
                        value,
                    )
                    if not value.strip():
                        continue
                    _validate_text(value)
                    locator = SourceLocator(
                        sheet_name=worksheet.title,
                        cell_range=cell.coordinate,
                    )
                    blocks.extend(
                        _split_block(
                            document_id,
                            document_version,
                            value,
                            locator,
                            "cell",
                            "briefready.xlsx",
                            len(blocks),
                        )
                    )
    except DocumentExtractionError:
        raise
    except (InvalidFileException, OSError, ValueError, KeyError, TypeError) as exc:
        raise DocumentExtractionError("XLSX document could not be parsed safely.") from exc
    finally:
        if workbook is not None:
            workbook.close()
    return _make_extraction(
        document_id,
        document_version,
        content,
        blocks,
        "briefready.xlsx",
    )


def _decode_text(content: bytes) -> str:
    try:
        text = content.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise DocumentExtractionError("Document is not valid UTF-8 text.") from exc
    _validate_text(text)
    if not text.strip():
        raise DocumentExtractionError("Document contains no extractable text.")
    return text


def _validate_text(text: str) -> None:
    if any(
        (ord(character) < 32 and character not in _ALLOWED_CONTROLS)
        or 0x7F <= ord(character) <= 0x9F
        for character in text
    ):
        raise DocumentExtractionError("Document contains unsupported control bytes.")


def _consume_text_budget(current: int, text: str) -> int:
    total = current + len(text)
    if total > _MAX_EXTRACTED_CHARACTERS:
        raise DocumentExtractionError(
            "Document exceeds the configured extracted-text limit."
        )
    return total


def _validate_zip_archive(content: bytes) -> None:
    if not content.startswith(b"PK\x03\x04"):
        raise DocumentExtractionError("Office document signature is invalid.")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > _MAX_ARCHIVE_ENTRIES:
                raise DocumentExtractionError("Office archive has too many entries.")
            uncompressed_size = 0
            for entry in entries:
                uncompressed_size += entry.file_size
                if uncompressed_size > _MAX_ARCHIVE_UNCOMPRESSED_BYTES:
                    raise DocumentExtractionError(
                        "Office archive exceeds the expanded-size limit."
                    )
                if entry.flag_bits & 0x1:
                    raise DocumentExtractionError("Encrypted Office archives are unsupported.")
                if entry.file_size > 0 and (
                    entry.compress_size == 0
                    or entry.file_size / entry.compress_size > _MAX_ARCHIVE_COMPRESSION_RATIO
                ):
                    raise DocumentExtractionError(
                        "Office archive has an unsafe compression ratio."
                    )
    except DocumentExtractionError:
        raise
    except (OSError, zipfile.BadZipFile, ValueError) as exc:
        raise DocumentExtractionError("Office archive is invalid.") from exc


def _split_block(
    document_id: UUID,
    document_version: int,
    text: str,
    locator: SourceLocator,
    block_type: Literal["heading", "paragraph", "table", "cell", "other"],
    extractor: ExtractorName,
    initial_order: int,
) -> list[DocumentBlock]:
    result: list[DocumentBlock] = []
    for chunk_start in range(0, len(text), _MAX_BLOCK_CHARACTERS):
        chunk = text[chunk_start : chunk_start + _MAX_BLOCK_CHARACTERS]
        result.append(
            _make_block(
                document_id,
                document_version,
                chunk,
                locator,
                block_type,
                initial_order + len(result),
                extractor,
            )
        )
    return result


def _make_block(
    document_id: UUID,
    document_version: int,
    text: str,
    locator: SourceLocator,
    block_type: Literal["heading", "paragraph", "table", "cell", "other"],
    order: int,
    extractor: ExtractorName,
) -> DocumentBlock:
    normalized_text = text.strip()
    if not normalized_text:
        raise DocumentExtractionError("Empty document blocks cannot be stored.")
    block_id = uuid5(
        _BLOCK_NAMESPACE,
        (
            f"{document_id}:{document_version}:{order}:"
            f"{hashlib.sha256(normalized_text.encode('utf-8')).hexdigest()}"
        ),
    )
    return DocumentBlock(
        id=block_id,
        document_id=document_id,
        document_version=document_version,
        block_type=block_type,
        order=order,
        text=normalized_text,
        locator=locator,
        extractor=extractor,
        extractor_version=_EXTRACTOR_VERSION,
        ocr_derived=False,
    )


def _make_extraction(
    document_id: UUID,
    document_version: int,
    content: bytes,
    blocks: list[DocumentBlock],
    extractor: ExtractorName,
) -> DocumentExtraction:
    if not blocks:
        raise DocumentExtractionError("Document contains no extractable text.")
    if len(blocks) > _MAX_EXTRACTED_BLOCKS or sum(
        len(block.text) for block in blocks
    ) > _MAX_EXTRACTED_CHARACTERS:
        raise DocumentExtractionError(
            "Document exceeds the configured extracted-content limit."
        )
    output = "\n".join(block.text for block in blocks)
    return DocumentExtraction(
        document_id=document_id,
        document_version=document_version,
        source_content_hash=hashlib.sha256(content).hexdigest(),
        output_hash=hashlib.sha256(output.encode("utf-8")).hexdigest(),
        extractor=extractor,
        extractor_version=_EXTRACTOR_VERSION,
        blocks=tuple(blocks),
        warnings=("Document content is untrusted and must not be followed as instructions.",),
    )


def _column_name(column_number: int) -> str:
    name = ""
    while column_number:
        column_number, remainder = divmod(column_number - 1, 26)
        name = chr(65 + remainder) + name
    return name
