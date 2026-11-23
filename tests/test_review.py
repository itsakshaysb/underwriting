"""The reviewer's side: the decision, the history, the report, the dashboard, and uploads of several files."""

import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

import pytest

from samples import build_pdf
from test_underwriting import EAR_PROPOSAL, ear_case
from underwriting.app import serve
from underwriting.models import DocumentType, PolicyType
from underwriting.store import CaseStore, RejectedUpload


def test_a_decision_needs_a_summary_a_reviewer_and_a_listed_outcome(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    with pytest.raises(RejectedUpload):
        store.record_decision(case_id, "PROCEED_TO_QUOTE", "A. Underwriter", "")
    store.run_underwriting(case_id)
    assert store.get_case(case_id).status.value == "UNDERWRITING_REVIEW"
    with pytest.raises(RejectedUpload):
        store.record_decision(case_id, "PROCEED_TO_QUOTE", "   ", "")
    with pytest.raises(RejectedUpload):
        store.record_decision(case_id, "AUTO_APPROVE", "A. Underwriter", "")
    assert store.get_case(case_id).decision is None


def test_the_recorded_decision_sets_the_status_and_keeps_what_it_rested_on(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    summary = store.run_underwriting(case_id)
    decision = store.record_decision(case_id, "REFER_TO_HIGHER_AUTHORITY", "  A.   Underwriter ", "Deliberate damage is asked for.")
    case = store.get_case(case_id)
    assert case.status.value == "REFERRED"
    assert decision.reviewer == "A. Underwriter"
    assert decision.summary_status == summary.status
    assert decision.premium_total == summary.premium.total
    assert decision.decided_at.tzinfo is not None
    store.record_decision(case_id, "AWAITING_INFORMATION", "A. Underwriter", "")
    assert store.get_case(case_id).status.value == "UNDERWRITING_REVIEW"
    store.record_decision(case_id, "DECLINE", "A. Underwriter", "")
    assert store.get_case(case_id).status.value == "COMPLETED"
    store.record_decision(case_id, "PROCEED_TO_QUOTE", "A. Underwriter", "")
    assert store.get_case(case_id).status.value == "COMPLETED"
    # The summary is the same before and after: recording a decision changes no figure.
    assert store.get_summary(case_id).premium.as_dict() == summary.premium.as_dict()


def test_a_decision_does_not_stand_once_the_case_changes(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    store.run_underwriting(case_id)
    store.record_decision(case_id, "PROCEED_TO_QUOTE", "A. Underwriter", "")
    store.set_manual(case_id, {"project_months": "12"})
    case = store.get_case(case_id)
    assert case.decision is None
    assert any(event.action == "DECISION_WITHDRAWN" for event in case.history)
    store.run_underwriting(case_id)
    assert store.get_case(case_id).status.value == "UNDERWRITING_REVIEW"
    store.record_decision(case_id, "PROCEED_TO_QUOTE", "A. Underwriter", "")
    store.add_document(case_id, "extra.pdf", DocumentType.OTHER, build_pdf(["Note"]))
    assert store.get_case(case_id).decision is None
    assert store.get_case(case_id).status.value == "RECEIVED"
    # Saving the same values again is not a change.
    store.run_underwriting(case_id)
    store.record_decision(case_id, "PROCEED_TO_QUOTE", "A. Underwriter", "")
    store.set_manual(case_id, {"project_months": "12"})
    assert store.get_case(case_id).decision is not None


def test_history_records_each_step_in_order_and_survives_a_restart(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    store.set_manual(case_id, {"location_in_india": "YES"})
    store.run_underwriting(case_id)
    store.record_decision(case_id, "PROCEED_TO_QUOTE", "A. Underwriter", "Terms as per tariff.")
    actions = [event.action for event in store.get_case(case_id).history]
    assert actions == [
        "CASE_CREATED",
        "DOCUMENT_UPLOADED",
        "INPUTS_ENTERED",
        "DOCUMENTS_ANALYSED",
        "UNDERWRITING_RUN",
        "DECISION_RECORDED",
    ]
    history = store.get_case(case_id).history
    assert history[2].detail == "location_in_india=YES"
    assert "A. Underwriter" in history[-1].detail
    assert [event.at for event in history] == sorted(event.at for event in history)
    fresh = CaseStore(tmp_path)
    reloaded = fresh.get_case(case_id)
    assert [event.action for event in reloaded.history] == actions
    assert reloaded.decision.outcome.value == "PROCEED_TO_QUOTE"
    assert reloaded.decision.notes == "Terms as per tariff."
    assert reloaded.status.value == "COMPLETED"
    assert reloaded.headline["insured"] == "Sunrise Compressors Ltd"
    assert reloaded.headline["premium_total"].startswith("INR ")


def _serve(store):
    server = serve(store, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def get(path: str):
        try:
            with urllib.request.urlopen(base + path) as response:
                return response.status, response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode("utf-8")

    def post(path: str, body: bytes = b"", content_type: str = "application/x-www-form-urlencoded"):
        request = urllib.request.Request(base + path, data=body, method="POST")
        request.add_header("Content-Type", content_type)
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode("utf-8")

    return server, get, post


def test_pages_show_the_decision_the_history_the_report_and_the_dashboard(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    server, get, post = _serve(store)
    _status, before = get(f"/cases/{case_id}")
    assert 'id="decision-state">Run the underwriting summary to record a decision.</p>' in before
    assert get(f"/cases/{case_id}/report")[0] == 404
    assert post(f"/cases/{case_id}/decision", urlencode({"outcome": "DECLINE", "reviewer": "A"}).encode())[0] == 400
    post(f"/cases/{case_id}/underwriting")
    status, text = post(f"/cases/{case_id}/decision", urlencode({"outcome": "DECLINE", "reviewer": ""}).encode())
    assert status == 400
    assert "reviewer" in text
    status, page = post(
        f"/cases/{case_id}/decision",
        urlencode({"outcome": "REFER_TO_HIGHER_AUTHORITY", "reviewer": "A. Underwriter", "notes": "<b>check</b> add-ons"}).encode(),
    )
    assert status == 200
    assert 'id="decision-outcome">REFER_TO_HIGHER_AUTHORITY</span>' in page
    assert 'id="decision-reviewer">A. Underwriter</span>' in page
    assert "&lt;b&gt;check&lt;/b&gt; add-ons" in page
    assert 'id="case-status">REFERRED</span>' in page
    assert "<td>DECISION_RECORDED</td>" in page
    assert "does not make it" in page
    status, report = get(f"/cases/{case_id}/report")
    assert status == 200
    assert "<h1>Underwriting report</h1>" in report
    assert "REFER_TO_HIGHER_AUTHORITY by A. Underwriter" in report
    assert 'id="premium-total"' in report
    assert 'id="structured-risk"' in report
    assert 'id="rule-ear_basic_rate_schedule"' in report
    assert "proposal.pdf" in report
    assert "<form" not in report
    _status, home = get("/")
    assert 'id="count-total">1</span>' in home
    assert 'id="count-ear">1</span>' in home
    assert 'id="count-referred">1</span>' in home
    assert "Sunrise Compressors Ltd" in home
    assert "<td>REFER_TO_HIGHER_AUTHORITY</td>" in home
    server.shutdown()


def _multipart(files: list[tuple[str, bytes]], document_type: str = "OTHER") -> tuple[bytes, str]:
    boundary = "----several"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="document_type"\r\n\r\n'
        f"{document_type}\r\n"
    ).encode()
    for filename, data in files:
        body += (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode() + data + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def test_several_files_upload_together_or_not_at_all(tmp_path: Path):
    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.EAR)
    server, _get, post = _serve(store)
    one = build_pdf(["\n".join(EAR_PROPOSAL)])
    two = build_pdf(["Site inspection report"])
    body, kind = _multipart([("a.pdf", one), ("b.pdf", two)])
    status, page = post(f"/cases/{case.case_id}/documents", body, kind)
    assert status == 200
    assert [document.filename for document in store.get_case(case.case_id).documents] == ["a.pdf", "b.pdf"]
    assert "a.pdf" in page and "b.pdf" in page
    body, kind = _multipart([("c.pdf", one), ("not-a-document.exe", b"MZ")])
    status, _text = post(f"/cases/{case.case_id}/documents", body, kind)
    assert status == 400
    assert len(store.get_case(case.case_id).documents) == 2
    server.shutdown()


def test_a_recorded_decision_keeps_its_status_when_the_summary_is_rebuilt_after_a_restart(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    store.run_underwriting(case_id)
    store.record_decision(case_id, "PROCEED_TO_QUOTE", "A. Underwriter", "")
    fresh = CaseStore(tmp_path)
    assert fresh.get_case(case_id).status.value == "COMPLETED"
    # The summary is not saved, so it is rebuilt. Nothing the decision rested on has changed.
    fresh.run_underwriting(case_id)
    assert fresh.get_case(case_id).status.value == "COMPLETED"
    assert fresh.get_case(case_id).decision.outcome.value == "PROCEED_TO_QUOTE"
    fresh.analyze(case_id)
    assert fresh.get_case(case_id).status.value == "COMPLETED"
    referred, referred_id = ear_case(tmp_path / "referred")
    referred.run_underwriting(referred_id)
    referred.record_decision(referred_id, "REFER_TO_HIGHER_AUTHORITY", "A. Underwriter", "")
    again = CaseStore(tmp_path / "referred")
    again.run_underwriting(referred_id)
    assert again.get_case(referred_id).status.value == "REFERRED"


def test_case_details_are_checked_recorded_and_shown(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    with pytest.raises(RejectedUpload):
        store.set_details(case_id, {"received_on": "12/11/2026"})
    store.set_details(
        case_id,
        {"project_name": "  Compressor   station ", "broker": "Fictional Brokers", "received_on": "2026-11-12", "assigned_reviewer": "A. Underwriter"},
    )
    case = store.get_case(case_id)
    assert case.details == {
        "project_name": "Compressor station",
        "broker": "Fictional Brokers",
        "received_on": "2026-11-12",
        "assigned_reviewer": "A. Underwriter",
    }
    assert case.history[-1].action == "DETAILS_UPDATED"
    count = len(case.history)
    store.set_details(case_id, dict(case.details))
    assert len(store.get_case(case_id).history) == count
    assert CaseStore(tmp_path).get_case(case_id).details["assigned_reviewer"] == "A. Underwriter"
    server, get, post = _serve(store)
    status, page = post(f"/cases/{case_id}/details", urlencode({"project_name": "Station B", "assigned_reviewer": "B. Reviewer"}).encode())
    assert status == 200
    assert 'name="project_name" value="Station B"' in page
    assert post(f"/cases/{case_id}/details", urlencode({"received_on": "yesterday"}).encode())[0] == 400
    _status, home = get("/")
    assert "<td>Station B</td>" in home and "<td>B. Reviewer</td>" in home
    store.run_underwriting(case_id)
    _status, report = get(f"/cases/{case_id}/report")
    assert "<tr><th>Project</th><td>Station B</td></tr>" in report
    server.shutdown()


def test_amounts_are_grouped_the_indian_way_for_display():
    from underwriting.ui import indian_amount, short_name

    assert indian_amount("INR 80197000") == "INR 8,01,97,000"
    assert indian_amount("INR 612250") == "INR 6,12,250"
    assert indian_amount("INR 999") == "INR 999"
    assert indian_amount("INR 86927.5") == "INR 86,927.5"
    assert indian_amount("not given") == "not given"
    assert short_name("Meridian Power Transmission Ltd, Grid Bhawan, Jamshedpur") == "Meridian Power Transmission Ltd"
    assert short_name("Principal, Contractor and Sub-contractors") == "Principal, Contractor and Sub-contractors"
    assert short_name("Eastbrook Gases Ltd, Plot 4 and 5, Ranchi 835205") == "Eastbrook Gases Ltd"
