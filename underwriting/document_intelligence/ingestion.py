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


def parse_document(filename: str, data: bytes):
    suffix = Path(filename).suffix.lower()
    if suffix == ".doc":
        return unsupported_parse("legacy DOC is stored but not parsed")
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
