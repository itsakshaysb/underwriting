"""Document reading measured against fictional submissions laid out like real ones."""

from decimal import Decimal
from pathlib import Path

from extraction_eval import CORRECT, UNREAD, analyse, evaluate, evaluate_all, tally
from realistic import filled_form, submissions, tariff_form_rows
from underwriting.document_intelligence.models import Cell, FieldStatus
from underwriting.document_intelligence.proposal_form import MINIMUM_QUESTIONS, QUESTIONS, read_form
from underwriting.document_intelligence.values import Money, ScalarOutcome, parse_money
from underwriting.models import DocumentType, PolicyType
from underwriting.store import CaseStore


def by_name(fragment: str):
    return next(item for item in submissions() if fragment in item.name)


def cells(rows: list[list[str]]) -> tuple[tuple[Cell, ...], ...]:
    return tuple(
        tuple(Cell(text, f"r{row + 1}c{column + 1}", None) for column, text in enumerate(line))
        for row, line in enumerate(rows)
    )


def test_nothing_is_misread_across_the_realistic_submissions():
    results = evaluate_all()
    counts = tally(results)
    problems = [result for result in results if result.outcome not in (CORRECT, UNREAD)]
    assert problems == []
    # 97 facts read correctly, or correctly kept as a conflict, a flag, or an empty field.
    assert counts[CORRECT] == 97
    # The request letter states 8 facts in running prose. They are not read; a person enters them.
    assert counts[UNREAD] == 8


def test_filled_tariff_forms_are_read_in_full():
    for fragment in ("residential tower", "air compressor station", "road project", "transformers", "saved as PDF"):
        results = evaluate(by_name(fragment))
        assert results
        assert all(result.outcome == CORRECT for result in results), fragment


def test_form_questions_are_the_ones_printed_in_the_tariffs():
    printed = {
        "CAR": " | ".join(" ".join(row) for row in tariff_form_rows("CAR")).replace("Cont- ractor", "Contractor"),
        "EAR": " | ".join(" ".join(row) for row in tariff_form_rows("EAR")).replace("Cont- ractor", "Contractor"),
    }

    def letters(text: str) -> str:
        return "".join(ch for ch in text.casefold().replace("’", "'") if ch.isalnum())

    for question, _fields, where in QUESTIONS:
        for policy in ("CAR", "EAR"):
            if policy in where:
                assert letters(question) in letters(printed[policy]), (question, policy)


def test_a_table_with_few_form_questions_is_not_treated_as_a_form():
    few = cells([["Contract Price", "Rs. 10,00,000"], ["Location of Contract site", "Pune"], ["Item", "Value"]])
    assert read_form(few) is None
    assert MINIMUM_QUESTIONS == 4


def test_blank_forms_and_placeholders_give_nothing(tmp_path: Path):
    for policy in ("CAR", "EAR"):
        assert read_form(cells(filled_form(policy, {}))) == []
    _store, _case_id, analysis = analyse(by_name("Blank CAR and EAR"), tmp_path)
    for _name, _label, fact in analysis.risk.named_fields():
        assert fact.status is FieldStatus.NOT_PROVIDED


def test_customs_duty_in_the_landed_cost_is_not_the_additional_customs_duty_cover(tmp_path: Path):
    _store, _case_id, analysis = analyse(by_name("air compressor station"), tmp_path)
    duty = analysis.risk.customs_duty
    assert duty.status is FieldStatus.EXTRACTED
    # Item 12.7 says Rs 30,00,000. The Rs 80,00,000 customs duty inside the landed cost is not this cover.
    assert duty.value.amount == Money(Decimal("3000000"), "INR")
    assert "Additional Customs Duty" in duty.evidence[0].excerpt
    assert "EAR tariff proposal form" in duty.evidence[0].section


def test_erected_value_is_the_ear_rating_sum_insured_and_not_the_form_total(tmp_path: Path):
    _store, _case_id, analysis = analyse(by_name("air compressor station"), tmp_path)
    assert analysis.risk.erected_value.value == Money(Decimal("180000000"), "INR")
    assert analysis.risk.sum_insured.value == Money(Decimal("180000000"), "INR")
    # The form's TOTAL SUM INSURED of Rs 21,80,00,000 also holds the limits of the additional covers.
    assert "Completely Erected value" in analysis.risk.sum_insured.evidence[0].excerpt


def test_vague_answers_are_flagged_and_not_made_firm(tmp_path: Path):
    _store, _case_id, analysis = analyse(by_name("filled in loosely"), tmp_path)
    risk = analysis.risk
    for name in ("project_duration", "contract_value", "sum_insured", "debris_removal_limit", "third_party_liability"):
        fact = getattr(risk, name)
        assert fact.status is FieldStatus.NEEDS_REVIEW, name
        assert fact.value is None
        assert fact.evidence, name
    assert risk.maintenance_period.status is FieldStatus.NOT_PROVIDED
    assert risk.pincode.status is FieldStatus.NOT_PROVIDED


def test_two_documents_that_disagree_stay_in_conflict(tmp_path: Path):
    _store, _case_id, analysis = analyse(by_name("transformers"), tmp_path)
    conflict = analysis.risk.sum_insured
    assert conflict.status is FieldStatus.CONFLICT
    assert {alternative.value.amount for alternative in conflict.alternatives} == {Decimal("310000000"), Decimal("320000000")}
    assert {item.filename for item in conflict.evidence} == {"proposal_form.docx", "broker_risk_details.xlsx"}


def test_pincode_is_taken_from_the_site_address_only(tmp_path: Path):
    _store, _case_id, analysis = analyse(by_name("residential tower"), tmp_path)
    pincode = analysis.risk.pincode
    # The principal is at 834001 and the contractor at 411001. The site is at 835205.
    assert pincode.value.code == "835205"
    assert "Location of Contract site" in pincode.evidence[0].excerpt


def test_amounts_in_crores_and_lakhs():
    assert parse_money("Rs. 62.5 Crores").value == Money(Decimal("625000000"), "INR")
    assert parse_money("Rs 75 Lakhs").value == Money(Decimal("7500000"), "INR")
    assert parse_money("INR 1 crore").value == Money(Decimal("10000000"), "INR")
    assert parse_money("₹ 2.25 lacs").value == Money(Decimal("225000"), "INR")
    no_currency = parse_money("12 crore")
    assert no_currency.outcome is ScalarOutcome.NEEDS_REVIEW
    for vague in ("Rs. 9.4 Cr approx.", "about Rs 5 crore", "Rs 25 lakhs AOA / Rs 50 lakhs AOY", "5% of contract value"):
        parsed = parse_money(vague)
        assert parsed.outcome is ScalarOutcome.NEEDS_REVIEW, vague
        assert parsed.value is None


def test_a_filled_form_and_a_few_entered_values_give_a_rated_case(tmp_path: Path):
    submission = by_name("air compressor station")
    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.EAR)
    for filename, kind, data in submission.documents:
        store.add_document(case.case_id, filename, DocumentType(kind), data)
    store.set_manual(case.case_id, {"tariff_risk_code": "010102", "location_in_india": "YES", "earthquake_occupancy": "INDUSTRIAL"})
    summary = store.run_underwriting(case.case_id)
    lines = {line.rule_id: line for line in summary.premium.lines}
    # Air Compressors, 14 months with 2 months of testing: 2.25 + 0.05 × 10 + 0.025 × 2 + 0.30 × 1 = 3.10 per mille.
    # 18,00,00,000 × 3.10 / 1000 = 5,58,000.
    assert lines["ear_basic_rate_schedule"].premium == "558000"
    # Debris removal 25,00,000 × 3.10 / 1000.
    assert lines["ear_debris_removal"].premium == "7750"
    # Surrounding property 2,00,00,000 × 1.55 / 1000, at half the basic rate.
    assert lines["ear_surrounding_property"].premium == "31000"
    # Third party 50,00,000 × 3.10 / 1000. The tariff limit above Rs 10 crore is 10% of the erected value.
    assert lines["ear_tpl_limit"].premium == "15500"
    assert summary.zone.zone == "IV"
    assert summary.zone.origin == "pincode list"
    assert summary.missing_information == ()


def test_a_form_saved_as_pdf_gives_the_same_facts_as_the_word_form(tmp_path: Path):
    for word, pdf in (
        ("residential tower: tariff proposal form (Word)", "residential tower: the tariff proposal form saved as PDF"),
        ("air compressor station: tariff proposal form (Word)", "air compressor station: the tariff proposal form saved as PDF"),
    ):
        _store, _id, from_word = analyse(by_name(word), tmp_path / "word" / word[:6])
        _store, _id, from_pdf = analyse(by_name(pdf), tmp_path / "pdf" / pdf[:6])
        for name in by_name(pdf).expected:
            assert getattr(from_pdf.risk, name).value == getattr(from_word.risk, name).value, (pdf, name)
        sample = from_pdf.risk.contract_value if word.startswith("residential") else from_pdf.risk.erected_value
        evidence = sample.evidence[0]
        assert evidence.page is not None
        assert evidence.cell.startswith(f"page {evidence.page},")
        assert "tariff proposal form" in evidence.section


def test_an_ordinary_pdf_is_not_read_as_a_form():
    from samples import build_pdf
    from underwriting.document_intelligence.pdf_parser import parse_pdf

    text = "Proposal for insurance\nThe insured is a contractor.\nContract Price is agreed.\nLocation of Contract site is Pune."
    parsed = parse_pdf(build_pdf([text]))
    assert parsed.tables == ()
