"""Optional language-model reading of prose: proposals, checked against the document, used only when accepted."""

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from realistic import submissions
from underwriting.agents.claude_client import MODEL
from underwriting.agents.proposals import ClaudeProseReader, FIELDS
from underwriting.app import serve
from underwriting.document_intelligence.models import FieldStatus
from underwriting.models import DocumentType, PolicyType
from underwriting.store import CaseStore

ERECTED = "The completely erected value of the plant is estimated at Rs. 96 Crores."
PERIOD = "Erection will take 16 months including a testing period of 2 months."
GOOD = [
    {"field": "erected_value", "value": "Rs. 96 Crores", "quote": ERECTED},
    {"field": "sum_insured", "value": "Rs. 96 Crores", "quote": ERECTED},
    {"field": "project_duration", "value": "16 months", "quote": PERIOD},
    {"field": "testing_period", "value": "2 months", "quote": PERIOD},
    {"field": "pincode", "value": "831001", "quote": "(PIN 831001)."},
    {"field": "third_party_liability", "value": "Rs. 1 Crore", "quote": "third party liability of Rs. 1 Crore any one accident."},
    {
        "field": "project_description",
        "value": "30 MW captive gas turbine power plant",
        "quote": "We are setting up a 30 MW captive gas turbine power plant at our works in Jamshedpur",
    },
]
BAD = [
    # The quote is not in the document.
    {"field": "contract_value", "value": "Rs. 120 Crores", "quote": "The contract price is Rs. 120 Crores."},
    # The quote is in the document, and the value is not in the quote.
    {"field": "sum_insured", "value": "Rs. 100 Crores", "quote": ERECTED},
    # The words are there, and they are not a zone.
    {"field": "earthquake_zone", "value": "fully fenced", "quote": "The site is fully fenced and has a hydrant system."},
    # Not a field the model is asked about.
    {"field": "cpm", "value": "Rs. 1 Crore", "quote": "third party liability of Rs. 1 Crore any one accident."},
    "not an item",
]


class FakeReader:
    def __init__(self, items) -> None:
        self.items = items
        self.asked: list[tuple[dict, str]] = []

    def read(self, wanted, document_text):
        self.asked.append((dict(wanted), document_text))
        return "OK", list(self.items)


def letter_case(tmp_path: Path, reader=None):
    submission = next(item for item in submissions() if "request letter only" in item.name)
    store = CaseStore(tmp_path, prose_reader=reader)
    case = store.create_case(PolicyType.EAR)
    for filename, kind, data in submission.documents:
        store.add_document(case.case_id, filename, DocumentType(kind), data)
    return store, case.case_id


def test_prose_reading_is_off_by_default(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("UNDERWRITING_LLM_EXTRACTION", raising=False)
    store, case_id = letter_case(tmp_path)
    assert store.prose_reading_enabled() is False
    result = store.run_proposals(case_id)
    assert result.status == "DISABLED"
    assert result.proposals == ()
    assert all(event.action != "PROSE_READ_BY_LANGUAGE_MODEL" for event in store.get_case(case_id).history)


def test_only_checked_proposals_are_kept(tmp_path: Path):
    reader = FakeReader(GOOD + BAD)
    store, case_id = letter_case(tmp_path, reader)
    result = store.run_proposals(case_id)
    assert result.status == "PROPOSED"
    assert result.discarded == len(BAD)
    by_field = {item.field: item for item in result.proposals}
    assert set(by_field) == {item["field"] for item in GOOD}
    # Rs. 96 Crores is 96 × 1,00,00,000, worked out by the parser and not by the model.
    assert by_field["erected_value"].shown == "INR 960000000"
    assert by_field["erected_value"].manual_field == "erected_value"
    assert by_field["erected_value"].manual_value == "960000000"
    assert by_field["project_duration"].manual_field == "project_months"
    assert by_field["project_duration"].manual_value == "16"
    assert by_field["testing_period"].manual_value == "2"
    assert by_field["third_party_liability"].manual_field == "third_party_limit"
    assert by_field["project_description"].manual_field is None
    assert all(item.page == 1 and item.filename == "request_letter.pdf" for item in result.proposals)
    wanted, text = reader.asked[0]
    assert set(wanted) <= set(FIELDS)
    assert "96 Crores" in text


def test_a_proposal_is_not_a_fact_until_a_person_accepts_it(tmp_path: Path):
    store, case_id = letter_case(tmp_path, FakeReader(GOOD))
    store.run_proposals(case_id)
    analysis = store.get_analysis(case_id)
    assert analysis.risk.sum_insured.status is FieldStatus.NOT_PROVIDED
    assert analysis.risk.project_duration.status is FieldStatus.NOT_PROVIDED
    before = store.run_underwriting(case_id)
    assert before.premium.total is None
    assert store.get_manual(case_id) == {}
    proposals = store.get_proposals(case_id).proposals
    for index, item in enumerate(proposals):
        if item.manual_field:
            store.accept_proposal(case_id, index)
    assert store.get_manual(case_id) == {
        "erected_value": "960000000",
        "sum_insured": "960000000",
        "project_months": "16",
        "testing_months": "2",
        "pincode": "831001",
        "third_party_limit": "10000000",
    }
    assert store.get_analysis(case_id).risk.sum_insured.status is FieldStatus.NOT_PROVIDED
    accepted = [event for event in store.get_case(case_id).history if event.action == "PROPOSAL_ACCEPTED"]
    assert len(accepted) == 6
    assert "request_letter.pdf" in accepted[0].detail and "96 Crores" in accepted[0].detail
    store.set_manual(case_id, {**store.get_manual(case_id), "tariff_risk_code": "070306", "location_in_india": "YES"})
    summary = store.run_underwriting(case_id)
    lines = {line.rule_id: line for line in summary.premium.lines}
    # Gas turbines up to 30 MW: 2.70 / 0.10 / 0.05 / 0.50. 16 months with 2 months of testing:
    # 2.70 + 0.10 × 10 + 0.05 × 4 + 0.50 × 1 = 4.40 per mille. 96,00,00,000 × 4.40 / 1000 = 42,24,000.
    assert lines["ear_basic_rate_schedule"].premium == "4224000"
    # Third party Rs 1 crore × 4.40 / 1000.
    assert lines["ear_tpl_limit"].premium == "44000"
    assert summary.tariff.manual_inputs["sum_insured"] == "960000000"
    assert summary.zone.zone == "IV"


def test_a_field_the_rules_already_read_is_not_asked_about(tmp_path: Path):
    reader = FakeReader([])
    store = CaseStore(tmp_path, prose_reader=reader)
    case = store.create_case(PolicyType.EAR)
    from samples import build_pdf

    store.add_document(case.case_id, "a.pdf", DocumentType.RFQ, build_pdf(["Sum insured: INR 5000000\nSome prose here."]))
    store.run_proposals(case.case_id)
    wanted, _text = reader.asked[0]
    assert "sum_insured" not in wanted
    assert "contract_value" in wanted


def test_accepting_needs_a_live_proposal_with_an_input(tmp_path: Path):
    import pytest

    from underwriting.store import RejectedUpload

    store, case_id = letter_case(tmp_path, FakeReader(GOOD))
    with pytest.raises(RejectedUpload):
        store.accept_proposal(case_id, 0)
    store.run_proposals(case_id)
    information_only = next(
        index for index, item in enumerate(store.get_proposals(case_id).proposals) if item.manual_field is None
    )
    with pytest.raises(RejectedUpload):
        store.accept_proposal(case_id, information_only)
    with pytest.raises(RejectedUpload):
        store.accept_proposal(case_id, 99)


def test_claude_prose_reader_takes_a_json_array_and_fails_closed():
    calls = []

    def client(text: str, stop_reason: str = "end_turn"):
        def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)], model=MODEL)

        return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))

    reply = 'Here is the list:\n[{"field": "pincode", "value": "831001", "quote": "(PIN 831001)."}]'
    status, items = ClaudeProseReader(client(reply)).read({"pincode": "the six-digit PIN code of the site"}, "(PIN 831001).")
    assert status == "OK"
    assert items == [{"field": "pincode", "value": "831001", "quote": "(PIN 831001)."}]
    assert "- pincode: the six-digit PIN code of the site" in calls[0]["messages"][0]["content"]
    assert "(PIN 831001)." in calls[0]["messages"][0]["content"]
    assert "discards anything that does not match" in calls[0]["system"]
    assert ClaudeProseReader(client("no list here")).read({}, "x") == ("FAILED", [])
    assert ClaudeProseReader(client("[not json]")).read({}, "x") == ("FAILED", [])
    assert ClaudeProseReader(client("", "refusal")).read({}, "x") == ("REFUSED", [])
    assert json.loads("[]") == []


def test_case_page_keeps_proposals_apart_and_accepts_one(tmp_path: Path):
    store, case_id = letter_case(tmp_path, FakeReader(GOOD + BAD))
    server = serve(store, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(path: str, body: bytes | None = None):
        request = urllib.request.Request(base + path, data=body, method="POST" if body is not None else "GET")
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode("utf-8")

    _status, before = call(f"/cases/{case_id}")
    assert "sends the text of this case's documents to the Anthropic API" in before
    assert 'id="proposals-state">The language model has not been asked on this case.</p>' in before
    status, page = call(f"/cases/{case_id}/proposals", b"")
    assert status == 200
    assert 'id="proposals-status">PROPOSED</span>' in page
    assert f'id="proposals-discarded">{len(BAD)}</span>' in page
    assert page.count('<tr class="proposal">') == len(GOOD)
    assert "Accept as entered value" in page and "For information" in page
    assert "A proposal is not a fact" in page
    assert call(f"/cases/{case_id}/proposals/accept", b"index=99")[0] == 400
    status, accepted = call(f"/cases/{case_id}/proposals/accept", b"index=0")
    assert status == 200
    assert 'name="erected_value" value="960000000"' in accepted
    assert "<td>PROPOSAL_ACCEPTED</td>" in accepted
    server.shutdown()
    plain = CaseStore(tmp_path / "plain")
    case = plain.create_case(PolicyType.CAR)
    other = serve(plain, "127.0.0.1", 0)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    with urllib.request.urlopen(f"http://127.0.0.1:{other.server_address[1]}/cases/{case.case_id}") as response:
        text = response.read().decode("utf-8")
    assert 'id="proposals-state">Language-model reading of prose is switched off.' in text
    other.shutdown()


def test_known_names_and_contact_details_are_masked_before_prose_is_sent(tmp_path: Path):
    from samples import build_pdf

    quote = "The contract price agreed with Sunrise Compressors Ltd is Rs. 12 Crores."
    reader = FakeReader([{"field": "contract_value", "value": "Rs. 12 Crores", "quote": "The contract price agreed with [PARTY_1] is Rs. 12 Crores."}])
    store = CaseStore(tmp_path, prose_reader=reader)
    case = store.create_case(PolicyType.EAR)
    text = f"Insured: Sunrise Compressors Ltd\nWrite to accounts@sunrise.example.\n{quote}"
    store.add_document(case.case_id, "letter.pdf", DocumentType.RFQ, build_pdf([text]))
    result = store.run_proposals(case.case_id)
    _wanted, sent = reader.asked[0]
    assert "Sunrise" not in sent and "accounts@sunrise.example" not in sent
    assert "[PARTY_1]" in sent and "[EMAIL_1]" in sent
    # The quote comes back with the placeholder, is restored here, and is then checked against the document.
    assert [item.quote for item in result.proposals] == [quote]
    assert result.proposals[0].shown == "INR 120000000"
