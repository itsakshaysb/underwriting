import zipfile
from io import BytesIO

from docx import Document
from docx.opc.exceptions import PackageNotFoundError

from underwriting.document_intelligence.limits import (
    MAX_DOCX_BLOCKS,
    MAX_UNCOMPRESSED_BYTES,
    MAX_UPLOAD_BYTES,
)
from underwriting.document_intelligence.models import (
    Cell,
    Location,
    ParseResult,
    ParseStatus,
    TextSpan,
    failed_parse,
)
from underwriting.document_intelligence.table_extractor import table_from_rows


def parse_docx(
    data: bytes,
    *,
    max_bytes: int = MAX_UPLOAD_BYTES,
    max_uncompressed: int = MAX_UNCOMPRESSED_BYTES,
    max_blocks: int = MAX_DOCX_BLOCKS,
) -> ParseResult:
    if len(data) > max_bytes:
        return failed_parse("file exceeds the 20 MB processing limit")
    if not data.startswith(b"PK"):
        return failed_parse("file content is not a DOCX document")
    try:
        if not zipfile.is_zipfile(BytesIO(data)):
            return failed_parse("file content is not a DOCX document")
        with zipfile.ZipFile(BytesIO(data)) as archive:
            uncompressed = sum(info.file_size for info in archive.infolist())
            names = archive.namelist()
    except zipfile.BadZipFile:
        return failed_parse("file content is not a DOCX document")
    if uncompressed > max_uncompressed:
        return failed_parse("file exceeds the uncompressed processing limit")
    if "word/document.xml" not in names:
        return failed_parse("DOCX is missing its document body")
    macros = any(name.endswith("vbaProject.bin") for name in names)
    try:
        document = Document(BytesIO(data))
        spans: list[TextSpan] = []
        section: str | None = None
        blocks = 0
        for index, paragraph in enumerate(document.paragraphs, start=1):
            blocks += 1
            if blocks > max_blocks:
                return failed_parse("DOCX exceeds the block limit")
            style = paragraph.style.name if paragraph.style is not None else ""
            text = paragraph.text.strip()
            if style.startswith("Heading") and text:
                section = text
            if not text:
                continue
            spans.append(TextSpan(text, Location(paragraph=index, section=section)))
        tables = []
        for index, table in enumerate(document.tables, start=1):
            blocks += 1
            if blocks > max_blocks:
                return failed_parse("DOCX exceeds the block limit")
            rows: list[list[Cell]] = []
            for row_index, row in enumerate(table.rows, start=1):
                rendered: list[Cell] = []
                for column_index, cell in enumerate(row.cells, start=1):
                    text = " ".join(cell.text.split())
                    rendered.append(Cell(text, f"r{row_index}c{column_index}", None))
                    if text:
                        spans.append(
                            TextSpan(
                                text,
                                Location(
                                    paragraph=None,
                                    table=f"Table {index}",
                                    cell=f"r{row_index}c{column_index}",
                                    section=section,
                                ),
                            )
                        )
                rows.append(rendered)
            built = table_from_rows(f"Table {index}", None, rows, section)
            if built is not None:
                tables.append(built)
    except (PackageNotFoundError, ValueError, KeyError) as error:
        return failed_parse(f"DOCX could not be read: {type(error).__name__}")
    except Exception as error:
        return failed_parse(f"DOCX could not be read: {type(error).__name__}")
    message = "Embedded macros were not executed." if macros else None
    if not any(span.text.strip() for span in spans):
        return ParseResult(
            ParseStatus.EMPTY,
            message or "Document has no paragraphs or table cells.",
            (),
            (),
            tuple(tables),
            (),
        )
    return ParseResult(ParseStatus.PARSED, message, tuple(spans), (), tuple(tables), ())
