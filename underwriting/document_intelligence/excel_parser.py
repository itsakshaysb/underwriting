import math
import zipfile
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from underwriting.document_intelligence.limits import (
    MAX_CELLS,
    MAX_SHEETS,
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


def parse_xlsx(
    data: bytes,
    *,
    max_bytes: int = MAX_UPLOAD_BYTES,
    max_uncompressed: int = MAX_UNCOMPRESSED_BYTES,
    max_sheets: int = MAX_SHEETS,
    max_cells: int = MAX_CELLS,
) -> ParseResult:
    if len(data) > max_bytes:
        return failed_parse("file exceeds the 20 MB processing limit")
    if not data.startswith(b"PK"):
        return failed_parse("file content is not an XLSX workbook")
    try:
        if not zipfile.is_zipfile(BytesIO(data)):
            return failed_parse("file content is not an XLSX workbook")
        with zipfile.ZipFile(BytesIO(data)) as archive:
            uncompressed = sum(info.file_size for info in archive.infolist())
            names = archive.namelist()
    except zipfile.BadZipFile:
        return failed_parse("file content is not an XLSX workbook")
    if uncompressed > max_uncompressed:
        return failed_parse("file exceeds the uncompressed processing limit")
    macros = any(name.endswith("vbaProject.bin") for name in names)
    workbook = None
    try:
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_vba=False)
        sheets: list[str] = []
        spans: list[TextSpan] = []
        tables = []
        seen = 0
        for sheet in workbook.worksheets:
            if len(sheets) >= max_sheets:
                return failed_parse("workbook exceeds the sheet limit")
            sheets.append(sheet.title)
            rows: list[list[Cell]] = []
            for row_index, row in enumerate(sheet.iter_rows(), start=1):
                seen += len(row)
                if seen > max_cells:
                    return failed_parse("workbook exceeds the cell limit")
                rendered: list[Cell] = []
                for column_index, cell in enumerate(row, start=1):
                    reference = getattr(cell, "coordinate", None) or f"{get_column_letter(column_index)}{row_index}"
                    text = cell_text(getattr(cell, "value", None))
                    rendered.append(Cell(text, reference, sheet.title))
                    if text:
                        spans.append(TextSpan(text, Location(sheet=sheet.title, cell=reference)))
                rows.append(rendered)
            end_ref = rows[-1][-1].reference if rows and rows[-1] else "A1"
            start_ref = rows[0][0].reference if rows and rows[0] else "A1"
            built = table_from_rows(f"{sheet.title}!{start_ref}:{end_ref}", sheet.title, rows)
            if built is not None:
                tables.append(built)
    except Exception as error:
        return failed_parse(f"XLSX could not be read: {type(error).__name__}")
    finally:
        if workbook is not None:
            workbook.close()
    message = "Embedded macros were not executed." if macros else None
    if not spans:
        empty_message = message or "Workbook has no cell values."
        return ParseResult(ParseStatus.EMPTY, empty_message, (), (), tuple(tables), tuple(sheets))
    return ParseResult(ParseStatus.PARSED, message, tuple(spans), (), tuple(tables), tuple(sheets))


def cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return ""
        if value.is_integer():
            return str(int(value))
        return format(Decimal(str(value)), "f")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()
