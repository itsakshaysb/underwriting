from io import BytesIO

from pypdf import PdfReader

from underwriting.document_intelligence.limits import MAX_PDF_PAGES, MAX_UPLOAD_BYTES
from underwriting.document_intelligence.pdf_layout import form_tables
from underwriting.document_intelligence.models import (
    Location,
    PageText,
    ParseResult,
    ParseStatus,
    TextSpan,
    failed_parse,
)


def parse_pdf(
    data: bytes,
    *,
    max_pages: int = MAX_PDF_PAGES,
    max_bytes: int = MAX_UPLOAD_BYTES,
) -> ParseResult:
    if len(data) > max_bytes:
        return failed_parse("file exceeds the 20 MB processing limit")
    if not data.startswith(b"%PDF"):
        return failed_parse("file content is not a PDF")
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            return failed_parse("encrypted PDF is not supported")
        total = len(reader.pages)
        if total > max_pages:
            return failed_parse("PDF exceeds the page limit")
        pages: list[PageText] = []
        spans: list[TextSpan] = []
        for index, page in enumerate(reader.pages, start=1):
            try:
                text = page.extract_text() or ""
            except Exception:
                pages.append(PageText(index, "", True))
                continue
            missing = text.strip() == ""
            pages.append(PageText(index, text, missing))
            if not missing:
                spans.append(TextSpan(text, Location(page=index)))
    except Exception as error:
        return failed_parse(f"PDF could not be read: {type(error).__name__}")
    if not pages:
        return failed_parse("PDF has no pages")
    if all(page.text_missing for page in pages):
        return ParseResult(
            ParseStatus.EMPTY,
            "No text could be extracted. OCR is not used.",
            (),
            tuple(pages),
            (),
            (),
        )
    return ParseResult(ParseStatus.PARSED, None, tuple(spans), tuple(pages), tuple(_forms(reader, pages)), ())


def _forms(reader: PdfReader, pages: list[PageText]) -> list:
    """A tariff proposal form saved as PDF, rebuilt from the layout text. Nothing when the pages hold no form."""
    if not any("proposal" in page.text.casefold() or "insured" in page.text.casefold() for page in pages):
        return []
    layout = []
    for page in pages:
        if page.text_missing:
            continue
        try:
            layout.append((page.page, reader.pages[page.page - 1].extract_text(extraction_mode="layout") or ""))
        except Exception:
            return []
    try:
        return form_tables(layout)
    except Exception:
        return []
