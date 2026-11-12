import socket
import threading
import zipfile
from datetime import date
from decimal import Decimal
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
from urllib.parse import urlencode

from openpyxl import Workbook

from tests.samples import build_pdf, document_bytes, encrypted_pdf, workbook_bytes
from underwriting.app import serve
from underwriting.document_intelligence.document_classifier import classify_text
from underwriting.document_intelligence.docx_parser import parse_docx
from underwriting.document_intelligence.excel_parser import parse_xlsx
from underwriting.document_intelligence.extractor import assemble_risk, extract_candidates
from underwriting.document_intelligence.ingestion import build_analysis, parse_document
from underwriting.document_intelligence.models import FieldStatus, ParseStatus
from underwriting.document_intelligence.pdf_parser import parse_pdf
from underwriting.document_intelligence.semantic import llm_calls_enabled
from underwriting.document_intelligence.values import Money, TextValue
from underwriting.models import DocumentType, PolicyType
from underwriting.store import CaseStore, FileTooLarge

PDF = b"%PDF-1.4 synthetic"


def _start(tmp_path: Path):
    store = CaseStore(tmp_path)
    server = serve(store, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, store


def _request(server, method: str, path: str, body: bytes = b"", headers=None):
    connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    connection.request(method, path, body=body, headers=headers or {})
    response = connection.getresponse()
    payload = response.read()
    location = response.getheader("Location")
    status = response.status
    connection.close()
    return status, location, payload.decode("utf-8")


def _create(server, policy: str) -> str:
    status, location, _body = _request(
        server,
        "POST",
        "/cases",
        urlencode({"policy_type": policy}).encode(),
        {"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status == 303
    assert location is not None
    return location.removeprefix("/cases/")


def _upload(server, case_id: str, filename: str, document_type: str, data: bytes):
    boundary = "----sprint2"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="document_type"\r\n\r\n'
        f"{document_type}\r\n"
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    return _request(
        server,
        "POST",
        f"/cases/{case_id}/documents",
        body,
        {"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )


def _analyze(server, case_id: str):
    return _request(server, "POST", f"/cases/{case_id}/analysis")


def _field(page: str, name: str) -> str:
    marker = f'data-field="{name}"'
    start = page.index(marker)
    end = page.index("</article>", start)
    return page[start:end]


def test_pdf_keeps_page_numbers_and_flags_missing_text():
    data = build_pdf(["Project Location: Pune", "", "Contract Value: INR 500000"])
    assert b"/FlateDecode" in data
    parsed = parse_pdf(data)
    assert parsed.status is ParseStatus.PARSED
    assert [page.page for page in parsed.pages] == [1, 2, 3]
    assert parsed.pages[0].text_missing is False
    assert "Pune" in parsed.pages[0].text
    assert parsed.pages[1].text_missing is True
    assert parsed.pages[1].text.strip() == ""
    assert "500000" in parsed.pages[2].text
    assert parsed.message is None


def test_blank_pdf_does_not_claim_ocr():
    parsed = parse_pdf(build_pdf(["", ""]))
    assert parsed.status is ParseStatus.EMPTY
    assert parsed.message == "No text could be extracted. OCR is not used."
    assert all(page.text_missing for page in parsed.pages)


def test_encrypted_and_malformed_pdfs_fail_clearly():
    encrypted = parse_pdf(encrypted_pdf())
    assert encrypted.status is ParseStatus.EXTRACTION_FAILED
    assert encrypted.message == "encrypted PDF is not supported"
    malformed = parse_pdf(b"%PDF-1.4\ntrailer\n%%EOF")
    assert malformed.status is ParseStatus.EXTRACTION_FAILED
    assert malformed.message is not None
    assert "OCR extracted" not in malformed.message
    oversized = parse_pdf(b"%PDF" + b"0" * 32, max_bytes=16)
    assert oversized.status is ParseStatus.EXTRACTION_FAILED
    assert "processing limit" in oversized.message
    too_many_pages = parse_pdf(build_pdf(["a", "b"]), max_pages=1)
    assert too_many_pages.message == "PDF exceeds the page limit"


def test_xlsx_preserves_sheet_names_cells_and_blank_sheets():
    def fill(workbook: Workbook):
        sheet = workbook.active
        sheet.title = "BOQ"
        sheet["A1"] = "Contract Value"
        sheet["B1"] = "INR 12,50,000"
        sheet["A2"] = None
        workbook.create_sheet("Empty")

    parsed = parse_xlsx(workbook_bytes(fill))
    assert parsed.status is ParseStatus.PARSED
    assert parsed.sheets == ("BOQ", "Empty")
    assert parsed.tables[0].rows[0][0].reference == "A1"
    assert parsed.tables[0].rows[0][1].reference == "B1"
    assert parsed.tables[0].rows[0][1].text == "INR 12,50,000"
    assert all(table.sheet != "Empty" for table in parsed.tables)


def test_xlsx_formula_is_not_executed_and_macros_are_ignored(tmp_path: Path):
    def fill(workbook: Workbook):
        sheet = workbook.active
        sheet.title = "Values"
        sheet["A1"] = "Contract Value"
        sheet["B1"] = "=1+1"

    raw = workbook_bytes(fill)
    parsed = parse_xlsx(raw)
    assert parsed.tables[0].rows[0][1].text == "=1+1"
    source = zipfile.ZipFile(BytesIO(raw))
    rewritten = BytesIO()
    with zipfile.ZipFile(rewritten, "w") as archive:
        for item in source.infolist():
            archive.writestr(item, source.read(item.filename))
        archive.writestr("xl/vbaProject.bin", b"not-a-macro")
    with_macro = parse_xlsx(rewritten.getvalue())
    assert with_macro.status is ParseStatus.PARSED
    assert with_macro.message == "Embedded macros were not executed."
    assert with_macro.tables[0].rows[0][1].text == "=1+1"


def test_empty_and_malformed_workbooks():
    parsed = parse_xlsx(workbook_bytes(lambda workbook: None))
    assert parsed.status is ParseStatus.EMPTY
    assert parsed.sheets
    assert parsed.message == "Workbook has no cell values."
    malformed = parse_xlsx(b"PK\x03\x04not-a-workbook")
    assert malformed.status is ParseStatus.EXTRACTION_FAILED
    tiny = parse_xlsx(workbook_bytes(lambda workbook: None), max_uncompressed=10)
    assert tiny.status is ParseStatus.EXTRACTION_FAILED
    assert "uncompressed" in tiny.message


def test_docx_paragraphs_tables_and_no_fabricated_pages():
    def fill(document):
        document.add_heading("Proposal", level=1)
        document.add_paragraph("Insured: Harbor Civil")
        table = document.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "Sum Insured"
        table.cell(0, 1).text = "INR 900000"
        table.cell(1, 0).text = "Fire Protection"
        table.cell(1, 1).text = "Yes"

    parsed = parse_docx(document_bytes(fill))
    assert parsed.status is ParseStatus.PARSED
    assert parsed.pages == ()
    paragraphs = [span for span in parsed.spans if span.location.paragraph is not None]
    assert paragraphs[0].location.paragraph == 1
    assert paragraphs[0].location.section == "Proposal"
    assert paragraphs[1].text == "Insured: Harbor Civil"
    assert paragraphs[1].location.paragraph == 2
    assert parsed.tables[0].reference == "Table 1"
    assert parsed.tables[0].rows[0][1].reference == "r1c2"
    assert all(span.location.page is None for span in parsed.spans)


def test_docx_empty_and_malformed():
    parsed = parse_docx(document_bytes(lambda document: None))
    assert parsed.status is ParseStatus.EMPTY
    malformed = parse_docx(b"PK\x03\x04not-a-document")
    assert malformed.status is ParseStatus.EXTRACTION_FAILED
    missing = parse_docx(b"PK\x03\x04" + b"0" * 64)
    assert missing.status is ParseStatus.EXTRACTION_FAILED


def test_unsupported_files_have_explicit_status():
    legacy = parse_document("tariff.doc", b"\xd0\xcf\x11\xe0" + b"\x00" * 8)
    assert legacy.status is ParseStatus.UNSUPPORTED
    assert "DOC" in legacy.message
    text = parse_document("notes.txt", b"hello")
    assert text.status is ParseStatus.UNSUPPORTED


def test_classifier_keeps_manual_type_and_reports_uncertainty():
    boq = classify_text("Bill of Quantities for civil works", "PROPOSAL")
    assert boq.classified_type == "BOQ"
    assert boq.discrepancy is True
    assert boq.manual_type == "PROPOSAL"
    same = classify_text("Request for Quotation from the owner", "RFQ")
    assert same.classified_type == "RFQ"
    assert same.discrepancy is False
    unknown = classify_text("Contractor: BuildCo", "RFQ")
    assert unknown.classified_type == "UNKNOWN"
    assert unknown.discrepancy is False
    review = classify_text("proposal form and bill of quantities", "SCHEDULE")
    assert review.status.value == "NEEDS_REVIEW"
    assert review.classified_type == "UNKNOWN"
    assert review.discrepancy is False


def test_labelled_pdf_extracts_typed_facts_with_evidence(tmp_path: Path):
    text = "\n".join(
        [
            "Request for Quotation",
            "Insured: Acme Civil",
            "Contract Value: INR 12,50,000",
            "Sum Insured: INR 900000",
            "Project Start Date: 01/04/2026",
            "Defects Liability Period: 12 months",
            "Earthquake Zone: Zone III",
        ]
    )
    data = build_pdf([text])
    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.CAR)
    store.add_document(case.case_id, "rfq.pdf", DocumentType.RFQ, data)
    analysis = store.analyze(case.case_id)
    risk = analysis.risk
    assert risk.insured.status is FieldStatus.EXTRACTED
    assert risk.insured.value == TextValue("Acme Civil")
    assert risk.insured.evidence[0].page == 1
    assert risk.insured.evidence[0].document_id == case.documents[0].document_id
    assert risk.contract_value.value == Money(Decimal("1250000"), "INR")
    assert risk.sum_insured.value == Money(Decimal("900000"), "INR")
    assert risk.contract_value.value != risk.sum_insured.value
    assert risk.currency.status is FieldStatus.NOT_PROVIDED
    assert risk.project_start_date.value == date(2026, 4, 1)
    assert risk.maintenance_period.value.count == 12
    assert risk.maintenance_period.value.unit == "month"
    assert risk.earthquake_zone.value.code == "Zone III"
    assert risk.principal.status is FieldStatus.NOT_PROVIDED
    assert risk.principal.value is None
    assert risk.contract_value.heuristic_confidence == 0.84
    assert case.documents[0].document_type is DocumentType.RFQ
    assert analysis.documents[0].classification.classified_type == "RFQ"
    assert analysis.documents[0].classification.discrepancy is False


def test_conflict_keeps_both_values(tmp_path: Path):
    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.EAR)
    store.add_document(
        case.case_id,
        "one.pdf",
        DocumentType.PROPOSAL,
        build_pdf(["Proposal\nContract Value: INR 1000000"]),
    )
    store.add_document(
        case.case_id,
        "two.pdf",
        DocumentType.CONTRACT,
        build_pdf(["Contract agreement\nContract Value: INR 2000000"]),
    )
    risk = store.analyze(case.case_id).risk
    assert risk.contract_value.status is FieldStatus.CONFLICT
    assert risk.contract_value.value is None
    assert risk.contract_value.heuristic_confidence is None
    amounts = {item.value.amount for item in risk.contract_value.alternatives}
    assert amounts == {Decimal("1000000"), Decimal("2000000")}
    names = {item.filename for item in risk.contract_value.evidence}
    assert names == {"one.pdf", "two.pdf"}


def test_table_equipment_ids_are_collected(tmp_path: Path):
    def fill(workbook: Workbook):
        sheet = workbook.active
        sheet.title = "Plant"
        sheet["A1"] = "Equipment ID"
        sheet["B1"] = "Description"
        sheet["A2"] = "EX-100"
        sheet["B2"] = "Crane"
        sheet["A3"] = "EX-200"
        sheet["B3"] = "Hoist"

    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.EAR)
    store.add_document(case.case_id, "plant.xlsx", DocumentType.EQUIPMENT_LIST, workbook_bytes(fill))
    risk = store.analyze(case.case_id).risk
    assert risk.equipment_identifiers.status is FieldStatus.EXTRACTED
    assert [item.text for item in risk.equipment_identifiers.value] == ["EX-100", "EX-200"]
    evidence = risk.equipment_identifiers.evidence
    assert {item.cell for item in evidence} == {"A2", "A3"}
    assert {item.sheet for item in evidence} == {"Plant"}
    assert all(item.page is None for item in evidence)


def test_docx_evidence_uses_paragraph_and_table_not_pages(tmp_path: Path):
    def fill(document):
        document.add_heading("Proposal", level=1)
        document.add_paragraph("Insured: Harbor Civil")
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "Sum Insured"
        table.cell(0, 1).text = "INR 900000"

    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.CAR)
    store.add_document(case.case_id, "slip.docx", DocumentType.PROPOSAL, document_bytes(fill))
    risk = store.analyze(case.case_id).risk
    assert risk.insured.evidence[0].paragraph == 2
    assert risk.insured.evidence[0].page is None
    assert risk.insured.evidence[0].section == "Proposal"
    assert risk.sum_insured.evidence[0].table == "Table 1"
    assert risk.sum_insured.evidence[0].cell == "r1c2"
    assert risk.sum_insured.evidence[0].page is None
    assert risk.sum_insured.value == Money(Decimal("900000"), "INR")


def test_formula_does_not_become_a_number(tmp_path: Path):
    def fill(workbook: Workbook):
        sheet = workbook.active
        sheet["A1"] = "Contract Value"
        sheet["B1"] = "=1+1"

    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.CAR)
    store.add_document(case.case_id, "boq.xlsx", DocumentType.BOQ, workbook_bytes(fill))
    fact = store.analyze(case.case_id).risk.contract_value
    assert fact.status is FieldStatus.NEEDS_REVIEW
    assert fact.value is None
    assert fact.evidence[0].excerpt == "=1+1"
    assert all(getattr(item.value, "amount", None) != Decimal("2") for item in fact.alternatives)


def test_unreadable_label_is_not_replaced_with_zero(tmp_path: Path):
    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.CAR)
    store.add_document(
        case.case_id,
        "rfq.pdf",
        DocumentType.RFQ,
        build_pdf(["Request for Quotation\nContract Value: see annex"]),
    )
    fact = store.analyze(case.case_id).risk.contract_value
    assert fact.status is FieldStatus.NEEDS_REVIEW
    assert fact.value is None
    assert fact.evidence[0].excerpt.startswith("Contract Value:")


def test_failed_document_does_not_block_another(tmp_path: Path):
    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.EAR)
    store.add_document(case.case_id, "bad.pdf", DocumentType.OTHER, b"%PDF-1.4\ntrailer\n%%EOF")
    store.add_document(
        case.case_id,
        "good.pdf",
        DocumentType.RFQ,
        build_pdf(["Request for Quotation\nInsured: Northwind"]),
    )
    (tmp_path / case.documents[1].file_reference).unlink()
    store.add_document(
        case.case_id,
        "kept.pdf",
        DocumentType.RFQ,
        build_pdf(["Request for Quotation\nPrincipal: Harbor Board"]),
    )
    analysis = store.analyze(case.case_id)
    statuses = {item.filename: item.parse_status for item in analysis.documents}
    assert statuses["bad.pdf"] is ParseStatus.EXTRACTION_FAILED
    assert statuses["good.pdf"] is ParseStatus.EXTRACTION_FAILED
    assert "missing" in next(item.message for item in analysis.documents if item.filename == "good.pdf")
    assert statuses["kept.pdf"] is ParseStatus.PARSED
    assert analysis.risk.principal.value == TextValue("Harbor Board")
    assert analysis.risk.insured.status is FieldStatus.NOT_PROVIDED


def test_analysis_runs_without_an_llm_key(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("UNDERWRITING_LLM_API_KEY", raising=False)
    monkeypatch.setenv("UNDERWRITING_LLM_API_KEY", "not-used")
    assert llm_calls_enabled() is False

    def explode(*_args, **_kwargs):
        raise AssertionError("network")

    monkeypatch.setattr(socket, "create_connection", explode)
    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.CAR)
    store.add_document(
        case.case_id,
        "rfq.pdf",
        DocumentType.RFQ,
        build_pdf(["Request for Quotation\nContractor: BuildCo"]),
    )
    called = {"count": 0}

    class Stub:
        def enrich(self, document_text: str) -> tuple:
            called["count"] += 1
            assert "BuildCo" in document_text
            return ()

    analysis = build_analysis(case, tmp_path, semantic=Stub())
    assert called["count"] == 1
    assert analysis.risk.contractor.value == TextValue("BuildCo")
    assert "probability" not in str(analysis.risk.contractor.heuristic_confidence)


def test_upload_limit_rejects_before_writing(tmp_path: Path):
    store = CaseStore(tmp_path, max_upload_bytes=16)
    case = store.create_case(PolicyType.CAR)
    try:
        store.add_document(case.case_id, "rfq.pdf", DocumentType.RFQ, b"%PDF-1.4 too large")
    except FileTooLarge as error:
        assert "16 bytes" in str(error)
    else:
        raise AssertionError("upload limit was not enforced")
    assert case.documents == []
    assert [path.name for path in tmp_path.rglob("*")] == ["cases.json"]


def test_case_page_shows_analysis_flags(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "CAR")
    other_id = _create(server, "EAR")
    _upload(
        server,
        case_id,
        "rfq.pdf",
        "RFQ",
        build_pdf(["Cover note", "", "Request for Quotation\nInsured: Acme Civil\nContract Value: INR 500000"]),
    )
    _upload(
        server,
        case_id,
        "other.pdf",
        "CONTRACT",
        build_pdf(["Contract agreement\nContract Value: INR 800000"]),
    )
    _upload(server, case_id, "legacy.doc", "OTHER", b"\xd0\xcf\x11\xe0" + b"\x00" * 32)
    _upload(
        server,
        other_id,
        "ear.pdf",
        "PROPOSAL",
        build_pdf(["Bill of Quantities\nPrincipal: Metro Authority"]),
    )
    before, _location, untouched = _request(server, "GET", f"/cases/{case_id}")
    assert before == 200
    assert 'id="analysis-state">Analysis has not been run.</p>' in untouched
    status, location, _body = _analyze(server, case_id)
    assert status == 303
    assert location == f"/cases/{case_id}"
    _status, _location, page = _request(server, "GET", f"/cases/{case_id}")
    assert 'id="analysis-policy">CAR</p>' in page
    assert 'id="case-status">READY_FOR_ANALYSIS</span>' in page
    assert "Page 2: text missing. OCR is not used." in page
    assert "probability" not in page
    contract = _field(page, "contract_value")
    assert "CONFLICT" in contract
    assert "Not selected" in contract
    assert "INR 500000" in contract
    assert "INR 800000" in contract
    missing = page.split('id="missing-fields"', 1)[1].split("</ul>", 1)[0]
    assert "Principal" in missing
    assert "Contract value" not in missing
    failures = page.split('id="parsing-failures"', 1)[1].split("</ul>", 1)[0]
    assert "legacy.doc" in failures
    assert "UNSUPPORTED" in failures
    assert "Manual type PROPOSAL kept. Automatic classification BOQ." not in page
    _status, _location, other = _request(server, "GET", f"/cases/{other_id}")
    assert "Acme Civil" not in other
    assert 'id="analysis-state">Analysis has not been run.</p>' in other
    _upload(server, case_id, "added.pdf", "RFQ", build_pdf(["Request for Quotation\nInsured: Later"]))
    _status, _location, cleared = _request(server, "GET", f"/cases/{case_id}")
    assert 'id="analysis-state">Analysis has not been run.</p>' in cleared
    assert store.get_analysis(case_id) is None
    _analyze(server, other_id)
    _status, _location, ear = _request(server, "GET", f"/cases/{other_id}")
    assert 'id="analysis-policy">EAR</p>' in ear
    assert "Manual type PROPOSAL kept. Automatic classification BOQ." in ear
    assert store.get_case(other_id).documents[0].document_type is DocumentType.PROPOSAL
    assert _field(ear, "principal").count("EXTRACTED") == 1
    server.shutdown()


def test_extract_candidates_do_not_copy_contract_value_into_sum_insured():
    from datetime import datetime, timezone

    from underwriting.models import Document, DocumentStatus

    parsed = parse_pdf(build_pdf(["Contract Value: INR 100"]))
    now = datetime.now(timezone.utc)
    document = Document("doc", "rfq.pdf", DocumentType.RFQ, "ref", now, DocumentStatus.UPLOADED)
    risk = assemble_risk(extract_candidates(document, parsed))
    assert risk.contract_value.status is FieldStatus.EXTRACTED
    assert risk.sum_insured.status is FieldStatus.NOT_PROVIDED


def test_earthquake_occupancy_is_read_only_when_it_is_industrial_or_non_industrial():
    from underwriting.document_intelligence.extractor import parse_field, resolve_label
    from underwriting.document_intelligence.values import Occupancy, ScalarOutcome

    assert resolve_label("Nature of occupancy:") == ("earthquake_occupancy", None)
    assert parse_field("earthquake_occupancy", "Industrial").value == Occupancy("INDUSTRIAL")
    assert parse_field("earthquake_occupancy", "Non-Industrial").value == Occupancy("NON_INDUSTRIAL")
    assert parse_field("earthquake_occupancy", "non industrial").value == Occupancy("NON_INDUSTRIAL")
    warehouse = parse_field("earthquake_occupancy", "Standalone warehouse")
    assert warehouse.outcome is ScalarOutcome.NEEDS_REVIEW
    assert warehouse.value is None


def test_legacy_doc_is_read_only_through_a_conversion():
    from samples import document_bytes
    from underwriting.document_intelligence.ingestion import parse_document

    word = b"\xd0\xcf\x11\xe0" + b"\x00" * 16 + "WordDocument".encode("utf-16-le") + b"\x00" * 16

    def converted(_data: bytes) -> bytes:
        return document_bytes(lambda document: document.add_paragraph("Sum insured: INR 5000000"))

    read = parse_document("proposal.doc", word, convert_doc=converted)
    assert read.status is ParseStatus.PARSED
    assert "LibreOffice conversion" in read.message
    assert any("Sum insured" in span.text for span in read.spans)
    unavailable = parse_document("proposal.doc", word, convert_doc=lambda _data: None)
    assert unavailable.status is ParseStatus.UNSUPPORTED
    assert "LibreOffice" in unavailable.message

    def broken(_data: bytes) -> bytes:
        raise OSError("no such program")

    assert parse_document("proposal.doc", word, convert_doc=broken).status is ParseStatus.UNSUPPORTED
    not_word = parse_document("proposal.doc", b"\xd0\xcf\x11\xe0" + b"\x00" * 64, convert_doc=converted)
    assert not_word.status is ParseStatus.UNSUPPORTED
    assert "does not hold a Word document" in not_word.message


def test_a_real_legacy_doc_converts_when_libreoffice_is_installed():
    import shutil
    from pathlib import Path

    import pytest

    from underwriting.document_intelligence.ingestion import parse_document

    if shutil.which("soffice") is None and shutil.which("libreoffice") is None:
        pytest.skip("LibreOffice is not installed")
    read = parse_document("CAR.DOC", Path("master-files/CAR.DOC").read_bytes())
    assert read.status is ParseStatus.PARSED
    assert "LibreOffice conversion" in read.message
    assert len(read.tables) > 10
    assert any("CONTRACTOR" in span.text.upper() for span in read.spans)
