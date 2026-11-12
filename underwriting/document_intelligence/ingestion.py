import shutil
import subprocess
import tempfile
from dataclasses import replace
from pathlib import Path

from underwriting.document_intelligence.docx_parser import parse_docx
from underwriting.document_intelligence.document_classifier import classify_text
from underwriting.document_intelligence.excel_parser import parse_xlsx
from underwriting.document_intelligence.extractor import Candidate, assemble_risk, extract_candidates
from underwriting.document_intelligence.models import (
    CaseAnalysis,
    DocumentIntelligence,
    ParseStatus,
    failed_parse,
    unsupported_parse,
)
from underwriting.document_intelligence.pdf_parser import parse_pdf
from underwriting.document_intelligence.semantic import NoLlmExtractor, SemanticExtractor
from underwriting.models import Case

_PARSERS = {
    ".pdf": parse_pdf,
    ".xlsx": parse_xlsx,
    ".docx": parse_docx,
}


_WORD_STREAM = "WordDocument".encode("utf-16-le")
_CONVERSION_SECONDS = 120


def convert_legacy_doc(data: bytes) -> bytes | None:
    """Convert a legacy Word file to DOCX with LibreOffice. None when LibreOffice is not installed or fails."""
    program = shutil.which("soffice") or shutil.which("libreoffice")
    if program is None:
        return None
    with tempfile.TemporaryDirectory() as raw:
        work = Path(raw)
        source = work / "in" / "document.doc"
        source.parent.mkdir()
        source.write_bytes(data)
        subprocess.run(
            [
                program,
                "--headless",
                f"-env:UserInstallation={(work / 'profile').as_uri()}",
                "--convert-to",
                "docx",
                "--outdir",
                str(work / "out"),
                str(source),
            ],
            capture_output=True,
            timeout=_CONVERSION_SECONDS,
            check=False,
        )
        converted = work / "out" / "document.docx"
        return converted.read_bytes() if converted.is_file() else None


def _parse_legacy_doc(data: bytes, convert):
    if _WORD_STREAM not in data:
        return unsupported_parse("legacy DOC is stored but not parsed: the file does not hold a Word document")
    try:
        converted = convert(data)
    except (OSError, subprocess.SubprocessError):
        converted = None
    if converted is None:
        return unsupported_parse(
            "legacy DOC is stored but not parsed: LibreOffice is needed to convert it and was not available"
        )
    parsed = parse_docx(converted)
    if parsed.status is not ParseStatus.PARSED:
        return parsed
    note = "Read through a LibreOffice conversion of the legacy DOC file."
    return replace(parsed, message=f"{note} {parsed.message}" if parsed.message else note)


def parse_document(filename: str, data: bytes, convert_doc=convert_legacy_doc):
    suffix = Path(filename).suffix.lower()
    if suffix == ".doc":
        return _parse_legacy_doc(data, convert_doc)
    parser = _PARSERS.get(suffix)
    if parser is None:
        return unsupported_parse("file type is not supported for parsing")
    return parser(data)


def build_analysis(case: Case, root: Path, semantic: SemanticExtractor | None = None) -> CaseAnalysis:
    adapter = semantic or NoLlmExtractor()
    documents: list[DocumentIntelligence] = []
    candidates: list[Candidate] = []
    for document in case.documents:
        path = root / document.file_reference
        try:
            data = path.read_bytes()
        except OSError:
            parsed = failed_parse("stored file is missing")
        else:
            parsed = parse_document(document.filename, data)
        text = "\n".join(span.text for span in parsed.spans)
        classification = classify_text(text, document.document_type.value)
        documents.append(
            DocumentIntelligence(
                document_id=document.document_id,
                filename=document.filename,
                manual_type=document.document_type.value,
                parse_status=parsed.status,
                message=parsed.message,
                classification=classification,
                pages=parsed.pages,
                sheets=parsed.sheets,
                tables_found=len(parsed.tables),
            )
        )
        if parsed.status is not ParseStatus.PARSED:
            continue
        candidates.extend(extract_candidates(document, parsed))
        for extra in adapter.enrich(text[:100_000]):
            if isinstance(extra, Candidate):
                candidates.append(extra)
    return CaseAnalysis(case.case_id, case.policy_type.value, tuple(documents), assemble_risk(candidates))
