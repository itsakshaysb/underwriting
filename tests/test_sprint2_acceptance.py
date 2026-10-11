import socket
from datetime import date
from decimal import Decimal

from openpyxl import Workbook

from tests.samples import build_pdf, document_bytes, workbook_bytes
from underwriting.document_intelligence.ingestion import parse_document
from underwriting.document_intelligence.models import FieldStatus, ParseStatus
from underwriting.document_intelligence.values import Duration, Money, Percentage, TextValue
from underwriting.models import DocumentType, PolicyType
from underwriting.store import CaseStore
from test_document_intelligence import _analyze, _create, _field, _request, _start, _upload


def test_exact_facts_types_and_source_locations(tmp_path):
    proposal = build_pdf(
        [
            "\n".join(
                [
                    "Proposal form",
                    "Project Location: Nhava Sheva, Mumbai",
                    "Currency: USD",
                    "Project Start Date: 01/04/2026",
                    "Project End Date: 31/03/2027",
                    "Project Duration: 12 months",
                    "Testing Period: 30 days",
                    "Maintenance Period: 24 months",
                    "Escalation Percentage: 7.5%",
                ]
            ),
            "\n".join(
                [
                    "Contract Value: INR 1250000",
                    "Sum Insured: INR 980000",
                    "Equipment Value: INR 450000",
                ]
            ),
        ]
    )

    def fill_sheet(workbook: Workbook):
        values = workbook.active
        values.title = "Values"
        values["A1"] = "Contract Value"
        values["B1"] = "INR 1250000"
        programme = workbook.create_sheet("Programme")
        programme["A1"] = "Project Duration"
        programme["B1"] = "12 months"
        workbook.create_sheet("Blank")

    def fill_docx(document):
        document.add_heading("Schedule of equipment", level=1)
        document.add_paragraph("Project Location: Nhava Sheva, Mumbai")
        table = document.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "Equipment Value"
        table.cell(0, 1).text = "INR 450000"
        table.cell(1, 0).text = "Sum Insured"
        table.cell(1, 1).text = "INR 980000"

    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.CAR)
    store.add_document(case.case_id, "proposal.pdf", DocumentType.PROPOSAL, proposal)
    store.add_document(case.case_id, "values.xlsx", DocumentType.BOQ, workbook_bytes(fill_sheet))
    store.add_document(case.case_id, "plant.docx", DocumentType.EQUIPMENT_LIST, document_bytes(fill_docx))
    risk = store.analyze(case.case_id).risk

    assert risk.contract_value.status is FieldStatus.EXTRACTED
    assert risk.contract_value.value == Money(Decimal("1250000"), "INR")
    assert {item.filename for item in risk.contract_value.evidence} == {"proposal.pdf", "values.xlsx"}
    pdf_contract = next(item for item in risk.contract_value.evidence if item.filename == "proposal.pdf")
    sheet_contract = next(item for item in risk.contract_value.evidence if item.filename == "values.xlsx")
    assert pdf_contract.page == 2
    assert pdf_contract.sheet is None
    assert pdf_contract.paragraph is None
    assert "INR 1250000" in pdf_contract.excerpt
    assert sheet_contract.page is None
    assert sheet_contract.sheet == "Values"
    assert sheet_contract.cell == "B1"
    assert sheet_contract.excerpt == "INR 1250000"

    assert risk.sum_insured.status is FieldStatus.EXTRACTED
    assert risk.sum_insured.value == Money(Decimal("980000"), "INR")
    assert risk.sum_insured.value != risk.contract_value.value
    sum_docx = next(item for item in risk.sum_insured.evidence if item.filename == "plant.docx")
    assert sum_docx.page is None
    assert sum_docx.table == "Table 1"
    assert sum_docx.cell == "r2c2"
    assert sum_docx.section == "Schedule of equipment"
    assert "980000" in sum_docx.excerpt

    assert risk.currency.status is FieldStatus.EXTRACTED
    assert risk.currency.value == TextValue("USD")
    assert risk.currency.evidence[0].page == 1
    assert "USD" in risk.currency.evidence[0].excerpt
    assert risk.currency.value.text != risk.contract_value.value.currency

    assert risk.project_location.status is FieldStatus.EXTRACTED
    assert risk.project_location.value == TextValue("Nhava Sheva, Mumbai")
    assert {item.page for item in risk.project_location.evidence} == {1, None}
    assert all("Nhava Sheva, Mumbai" in item.excerpt for item in risk.project_location.evidence)

    assert risk.project_start_date.status is FieldStatus.EXTRACTED
    assert risk.project_start_date.value == date(2026, 4, 1)
    assert risk.project_end_date.status is FieldStatus.EXTRACTED
    assert risk.project_end_date.value == date(2027, 3, 31)
    assert risk.project_start_date.evidence[0].page == 1
    assert risk.project_end_date.evidence[0].page == 1

    assert risk.project_duration.status is FieldStatus.EXTRACTED
    assert risk.project_duration.value == Duration(12, "month")
    duration_sheet = next(item for item in risk.project_duration.evidence if item.filename == "values.xlsx")
    assert duration_sheet.sheet == "Programme"
    assert duration_sheet.cell == "B1"
    assert duration_sheet.page is None

    assert risk.testing_period.status is FieldStatus.EXTRACTED
    assert risk.testing_period.value == Duration(30, "day")
    assert risk.maintenance_period.status is FieldStatus.EXTRACTED
    assert risk.maintenance_period.value == Duration(24, "month")
    assert risk.testing_period.value != risk.maintenance_period.value

    assert risk.equipment_value.status is FieldStatus.EXTRACTED
    assert risk.equipment_value.value == Money(Decimal("450000"), "INR")
    equipment_docx = next(item for item in risk.equipment_value.evidence if item.filename == "plant.docx")
    assert equipment_docx.page is None
    assert equipment_docx.cell == "r1c2"
    assert "INR 450000" in equipment_docx.excerpt

    assert risk.escalation_percentage.status is FieldStatus.EXTRACTED
    assert risk.escalation_percentage.value == Percentage(Decimal("7.5"))
    assert risk.escalation_percentage.evidence[0].page == 1
    assert "7.5%" in risk.escalation_percentage.evidence[0].excerpt

    assert risk.principal.status is FieldStatus.NOT_PROVIDED
    assert risk.principal.value is None
    assert risk.principal.evidence == ()
    assert risk.imported_equipment_value.status is FieldStatus.NOT_PROVIDED
    assert risk.imported_equipment_value.value is None


def test_ambiguous_dates_and_amounts_need_review(tmp_path):
    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.EAR)
    store.add_document(
        case.case_id,
        "ambiguous.pdf",
        DocumentType.RFQ,
        build_pdf(
            [
                "\n".join(
                    [
                        "Request for Quotation",
                        "Project Start Date: 04/13/2026",
                        "Project End Date: next year",
                        "Contract Value: about INR 2500000",
                        "Sum Insured: 2500000",
                        "Escalation Percentage: roughly 10%",
                        "Project Duration: several months",
                    ]
                )
            ]
        ),
    )
    risk = store.analyze(case.case_id).risk
    assert risk.project_start_date.status is FieldStatus.NEEDS_REVIEW
    assert risk.project_start_date.value is None
    assert "04/13/2026" in risk.project_start_date.evidence[0].excerpt
    assert risk.project_end_date.status is FieldStatus.NEEDS_REVIEW
    assert risk.project_end_date.value is None
    assert risk.contract_value.status is FieldStatus.NEEDS_REVIEW
    assert risk.contract_value.value is None
    assert risk.contract_value.alternatives == ()
    assert "about INR 2500000" in risk.contract_value.evidence[0].excerpt
    assert risk.sum_insured.status is FieldStatus.NEEDS_REVIEW
    assert risk.sum_insured.value is None
    assert risk.sum_insured.alternatives[0].value == Money(Decimal("2500000"), None)
    assert risk.escalation_percentage.status is FieldStatus.NEEDS_REVIEW
    assert risk.escalation_percentage.value is None
    assert risk.project_duration.status is FieldStatus.NEEDS_REVIEW
    assert risk.project_duration.value is None
    assert risk.currency.status is FieldStatus.NOT_PROVIDED


def test_manual_type_survives_disagreement_and_cases_stay_separate(tmp_path, monkeypatch):
    def explode(*_args, **_kwargs):
        raise AssertionError("network")

    monkeypatch.delenv("UNDERWRITING_LLM_API_KEY", raising=False)
    monkeypatch.setattr(socket, "create_connection", explode)
    store = CaseStore(tmp_path)
    car = store.create_case(PolicyType.CAR)
    ear = store.create_case(PolicyType.EAR)
    store.add_document(
        car.case_id,
        "quantities.pdf",
        DocumentType.PROPOSAL,
        build_pdf(["Bill of Quantities\nContract Value: INR 100000"]),
    )
    store.add_document(
        ear.case_id,
        "ear-slip.pdf",
        DocumentType.PROPOSAL,
        build_pdf(["Proposal form\nProject Location: Paradeep"]),
    )
    car_analysis = store.analyze(car.case_id)
    ear_analysis = store.analyze(ear.case_id)
    assert store.get_case(car.case_id).documents[0].document_type is DocumentType.PROPOSAL
    assert car_analysis.documents[0].classification.classified_type == "BOQ"
    assert car_analysis.documents[0].classification.discrepancy is True
    assert car_analysis.documents[0].manual_type == "PROPOSAL"
    assert car_analysis.risk.contract_value.value == Money(Decimal("100000"), "INR")
    assert car_analysis.risk.contract_value.evidence[0].document_id == car.documents[0].document_id
    assert ear_analysis.policy_type == "EAR"
    assert ear_analysis.risk.project_location.value == TextValue("Paradeep")
    assert ear_analysis.risk.contract_value.status is FieldStatus.NOT_PROVIDED
    assert all(item.filename != "quantities.pdf" for item in ear_analysis.risk.project_location.evidence)
    assert {item.document_id for item in car_analysis.risk.contract_value.evidence} == {car.documents[0].document_id}


def test_page_shows_exact_structured_risk_for_both_policies(tmp_path):
    server, store = _start(tmp_path)
    car_id = _create(server, "CAR")
    ear_id = _create(server, "EAR")
    _upload(
        server,
        car_id,
        "proposal.pdf",
        "PROPOSAL",
        build_pdf(["Proposal form\nContract Value: INR 1250000\nProject Start Date: 01/04/2026"]),
    )
    def fill_programme(workbook: Workbook):
        sheet = workbook.active
        sheet.title = "Programme"
        sheet["A1"] = "Project Duration"
        sheet["B1"] = "18 months"

    _upload(server, ear_id, "programme.xlsx", "SCHEDULE", workbook_bytes(fill_programme))
    assert _analyze(server, car_id)[0] == 303
    assert _analyze(server, ear_id)[0] == 303
    _status, _location, car_page = _request(server, "GET", f"/cases/{car_id}")
    _status, _location, ear_page = _request(server, "GET", f"/cases/{ear_id}")
    contract = _field(car_page, "contract_value")
    assert "EXTRACTED" in contract
    assert "INR 1250000" in contract
    assert "page 1" in contract
    assert "proposal.pdf" in contract
    started = _field(car_page, "project_start_date")
    assert "2026-04-01" in started
    assert "INR 1250000" not in ear_page
    duration = _field(ear_page, "project_duration")
    assert "EXTRACTED" in duration
    assert "18 months" in duration
    assert "sheet Programme" in duration
    assert "cell B1" in duration
    assert "page " not in duration
    assert store.get_case(car_id).documents[0].document_type is DocumentType.PROPOSAL
    assert store.get_case(ear_id).policy_type is PolicyType.EAR
    server.shutdown()


def test_unreadable_and_missing_files_are_explicit(tmp_path):
    unsupported = parse_document("notes.txt", b"hello")
    assert unsupported.status is ParseStatus.UNSUPPORTED
    assert unsupported.pages == ()
    assert unsupported.sheets == ()
    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.CAR)
    store.add_document(case.case_id, "gone.pdf", DocumentType.RFQ, build_pdf(["Insured: Kept"]))
    (tmp_path / case.documents[0].file_reference).unlink()
    analysis = store.analyze(case.case_id)
    assert analysis.documents[0].parse_status is ParseStatus.EXTRACTION_FAILED
    assert analysis.documents[0].message == "stored file is missing"
    assert analysis.risk.insured.status is FieldStatus.NOT_PROVIDED
    assert analysis.risk.insured.value is None
