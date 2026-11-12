"""The optional language-model council: what it is sent, what is kept of its replies, and what it cannot change."""

import json
from pathlib import Path

import pytest

from samples import build_pdf
from test_underwriting import EAR_PROPOSAL
from underwriting.agents.claude_client import Reply
from underwriting.agents.council import unsupported_figures
from underwriting.app import case_page, report_page
from underwriting.models import DocumentType, PolicyType
from underwriting.privacy.masking import Masker
from underwriting.store import CaseStore, RejectedUpload

INSPECTION = "\n".join(
    [
        "Site inspection report",
        "Prepared for Sunrise Compressors Ltd. Contact: site@sunrise.example",
        "The compressor house foundation rests on filled ground of about 2 metres.",
        "The nearest fire hydrant is 400 metres from the storage yard.",
        "Storm water from the access road drains towards the storage yard.",
    ]
)
ENGINEERING_REPLY = {
    "findings": [
        {
            "topic": "Foundation",
            "finding": "The foundation sits on filled ground, which raises the chance of settlement during erection.",
            "quotes": ["The compressor house foundation rests on filled ground of about 2 metres."],
        },
        {"topic": "Invented", "finding": "The roof is unsafe.", "quotes": ["The roof trusses are badly corroded."]},
        {
            "topic": "Invented figure",
            "finding": "Fixing the drainage would cost about Rs 7500000.",
            "quotes": ["Storm water from the access road drains towards the storage yard."],
        },
        "not a finding",
    ],
    "questions": ["Has [PARTY_1] commissioned a soil report for the filled ground?"],
}
GUIDELINES_REPLY = {
    "findings": [
        {"topic": "Deliberate damage", "finding": "The cover is asked for and the guideline says it is not given.", "clauses": ["UWG-6.4"]},
        {"topic": "Unknown clause", "finding": "A clause that was not supplied.", "clauses": ["UWG-99.9"]},
        {"topic": "No clause", "finding": "A finding with nothing behind it.", "clauses": []},
    ],
    "questions": ["Is the request for deliberate damage firm?"],
}
CHAIR_REPLY = {
    "summary": "An erection risk for [PARTY_1] with one cover the guideline does not give and a foundation on filled ground.",
    "agreements": ["The guideline and the reference list both leave out deliberate damage."],
    "tensions": ["The earthquake line is not rated for the 18 month period."],
    "questions": ["Ask for a soil report."],
}


class FakeAsker:
    def __init__(self, engineering=ENGINEERING_REPLY, guidelines=GUIDELINES_REPLY, chair=CHAIR_REPLY) -> None:
        self.replies = {"engineering view": engineering, "authority matrix": guidelines, "Your job is to chair": chair}
        self.sent: list[tuple[str, str]] = []

    def __call__(self, system: str, user_text: str) -> Reply:
        self.sent.append((system, user_text))
        for marker, body in self.replies.items():
            if marker in system:
                text = body if isinstance(body, str) else json.dumps(body)
                return Reply("OK", text, "fake-model", "")
        raise AssertionError("unexpected role")


def council_case(tmp_path: Path, asker=None, with_report: bool = True):
    store = CaseStore(tmp_path, council_asker=asker)
    case = store.create_case(PolicyType.EAR)
    store.add_document(case.case_id, "proposal.pdf", DocumentType.PROPOSAL, build_pdf(["\n".join(EAR_PROPOSAL)]))
    if with_report:
        store.add_document(case.case_id, "inspection.pdf", DocumentType.RISK_INSPECTION, build_pdf([INSPECTION]))
    return store, case.case_id


def test_the_council_is_off_by_default_and_needs_a_summary(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("UNDERWRITING_LLM_COUNCIL", raising=False)
    store, case_id = council_case(tmp_path)
    assert store.council_available() is False
    with pytest.raises(RejectedUpload):
        store.run_council(case_id)
    store.run_underwriting(case_id)
    result = store.run_council(case_id)
    assert result.status == "DISABLED"
    assert result.reports == () and result.chair is None
    assert all(event.action != "COUNCIL_ASKED" for event in store.get_case(case_id).history)


def test_names_and_contact_details_never_leave_and_each_role_gets_only_its_material(tmp_path: Path):
    asker = FakeAsker()
    store, case_id = council_case(tmp_path, asker)
    store.run_underwriting(case_id)
    result = store.run_council(case_id)
    assert len(asker.sent) == 3
    for _system, text in asker.sent:
        assert "Sunrise" not in text
        assert "site@sunrise.example" not in text
    engineering_text = asker.sent[0][1]
    assert "[PARTY_1]" in engineering_text and "[EMAIL_1]" in engineering_text
    assert "filled ground of about 2 metres" in engineering_text
    # The engineering analyst reads inspection and engineering reports, not the proposal.
    assert [report["name"] for report in json.loads(engineering_text)["reports"]] == ["inspection.pdf"]
    clauses = json.loads(asker.sent[1][1])["clauses"]
    assert {"UWG-6.4", "TRY-3.2"} <= {clause["id"] for clause in clauses}
    assert all(clause["kind"] != "TARIFF" for clause in clauses)
    assert result.sent["reports_sent"] == ["inspection.pdf"]
    assert result.sent["company_clauses_sent"] == len(clauses)
    assert result.sent["confidential_clauses_sent"] >= 1
    assert result.sent["replaced_with_placeholders"]["PARTY"] == 1
    assert "do not recommend accepting or declining" in asker.sent[0][0].lower()


def test_only_findings_with_a_checked_basis_are_kept(tmp_path: Path):
    store, case_id = council_case(tmp_path, FakeAsker())
    store.run_underwriting(case_id)
    result = store.run_council(case_id)
    assert result.status == "COMPLETED"
    engineering, guidelines = result.reports
    assert engineering.status == "OK"
    assert [finding.topic for finding in engineering.findings] == ["Foundation"]
    assert engineering.findings[0].basis == (
        'inspection.pdf: "The compressor house foundation rests on filled ground of about 2 metres."',
    )
    # Dropped: a quote that is not in the report, a figure that is not in the material, and a non-finding.
    assert engineering.dropped == 3
    # The placeholder is turned back into the name only here, on this machine.
    assert engineering.questions == ("Has Sunrise Compressors Ltd commissioned a soil report for the filled ground?",)
    assert guidelines.status == "OK"
    assert [finding.topic for finding in guidelines.findings] == ["Deliberate damage"]
    assert guidelines.findings[0].basis[0].startswith("UWG-6.4 (underwriting_guidelines.md,")
    assert guidelines.dropped == 2
    assert result.chair.status == "OK"
    assert "Sunrise Compressors Ltd" in result.chair.summary
    assert result.chair.unsupported_figures == ()


def test_the_council_changes_nothing_in_the_summary(tmp_path: Path):
    store, case_id = council_case(tmp_path, FakeAsker())
    before = store.run_underwriting(case_id).as_dict()
    store.run_council(case_id)
    after = store.get_summary(case_id).as_dict()
    assert after == before
    assert store.get_case(case_id).status.value == "UNDERWRITING_REVIEW"
    assert store.get_case(case_id).decision is None
    event = store.get_case(case_id).history[-1]
    assert event.action == "COUNCIL_ASKED"
    assert event.detail == "COMPLETED: 2 findings kept, 5 dropped"


def test_a_chair_note_with_a_figure_from_nowhere_is_flagged(tmp_path: Path):
    chair = dict(CHAIR_REPLY, summary="The premium should be about Rs 123456 for this risk.")
    store, case_id = council_case(tmp_path, FakeAsker(chair=chair))
    store.run_underwriting(case_id)
    result = store.run_council(case_id)
    assert result.chair.status == "FLAGGED"
    assert result.chair.unsupported_figures == ("123456",)
    assert "treat those with care" in result.chair.note
    assert unsupported_figures("Total INR 94,500 on 20000000", "total 94500; sum insured 2,00,00,000") == ()
    assert unsupported_figures("about 999 metres", "400 metres") == ("999",)
    assert unsupported_figures("2 months and 18 months", "") == ()


def test_roles_are_skipped_when_they_have_nothing_to_read(tmp_path: Path, monkeypatch):
    asker = FakeAsker()
    store, case_id = council_case(tmp_path, asker, with_report=False)
    monkeypatch.setenv("UNDERWRITING_COMPANY_KNOWLEDGE", "none")
    store.run_underwriting(case_id)
    result = store.run_council(case_id)
    engineering, guidelines = result.reports
    assert engineering.status == "SKIPPED" and "no inspection or engineering report" in engineering.note
    assert guidelines.status == "SKIPPED" and "No company clause" in guidelines.note
    # Only the chair was asked.
    assert len(asker.sent) == 1
    assert result.sent["reports_sent"] == [] and result.sent["company_clauses_sent"] == 0


def test_nothing_is_sent_when_a_name_survives_masking(tmp_path: Path, monkeypatch):
    asker = FakeAsker()
    store, case_id = council_case(tmp_path, asker)
    store.run_underwriting(case_id)
    monkeypatch.setattr(Masker, "mask", lambda self, text: text)
    result = store.run_council(case_id)
    assert result.status == "BLOCKED"
    assert "Nothing was sent" in result.note
    assert asker.sent == []


def test_a_reply_that_is_not_the_object_asked_for_fails_that_role_only(tmp_path: Path):
    store, case_id = council_case(tmp_path, FakeAsker(engineering="I could not read the report."))
    store.run_underwriting(case_id)
    result = store.run_council(case_id)
    engineering, guidelines = result.reports
    assert engineering.status == "FAILED" and engineering.findings == ()
    assert guidelines.status == "OK"
    assert result.status == "COMPLETED"

    def refuses(system: str, user_text: str) -> Reply:
        return Reply("REFUSED", None, "fake-model", "The model declined the request.")

    other, other_id = council_case(tmp_path / "other", refuses)
    other.run_underwriting(other_id)
    refused = other.run_council(other_id)
    assert refused.status == "FAILED"
    assert [report.status for report in refused.reports] == ["REFUSED", "REFUSED"]
    assert refused.chair.status == "REFUSED"


def test_the_council_is_cleared_when_the_summary_is_run_again(tmp_path: Path):
    store, case_id = council_case(tmp_path, FakeAsker())
    store.run_underwriting(case_id)
    store.run_council(case_id)
    assert store.get_council(case_id) is not None
    store.run_underwriting(case_id)
    assert store.get_council(case_id) is None


def test_pages_show_the_council_apart_from_the_summary(tmp_path: Path):
    store, case_id = council_case(tmp_path, FakeAsker())
    summary = store.run_underwriting(case_id)
    case = store.get_case(case_id)
    asked = case_page(case, store.get_analysis(case_id), summary=summary, council_available=True)
    assert "Ask the council" in asked
    assert "replaced with placeholders first" in asked
    assert 'id="council-state">The council has not been asked on this summary.</p>' in asked
    council = store.run_council(case_id)
    page = case_page(case, store.get_analysis(case_id), summary=summary, council=council, council_available=True)
    assert 'id="council-status">COMPLETED</span>' in page
    assert 'id="council-engineering_analyst"' in page and 'id="council-guidelines_and_treaty_analyst"' in page
    assert 'id="chair-status">OK</span>' in page
    assert "filled ground of about 2 metres" in page
    assert "UWG-6.4 (underwriting_guidelines.md" in page
    assert "it does not decide" in page
    assert 'id="council-sent"' in page
    off = case_page(case, store.get_analysis(case_id), summary=summary)
    assert 'id="council-state">The language-model council is switched off.</p>' in off
    report = report_page(case, store.get_analysis(case_id), summary, council)
    assert "<h2>Language-model council</h2>" in report and 'id="chair-summary"' in report
    assert "<h2>Language-model council</h2>" not in report_page(case, store.get_analysis(case_id), summary)
