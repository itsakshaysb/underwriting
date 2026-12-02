"""The stages after document reading: inputs, zone, classification, exposure, add-ons, premium, referral, summary."""

import json
import threading
import urllib.request
from decimal import Decimal
from pathlib import Path

from samples import build_pdf
from underwriting.addon_engine.engine import assess_addons, best_match, tokens
from underwriting.agents.commentary import Commentary, NoCommentator, build_brief, commentary_for, needs_commentary
from underwriting.app import serve
from underwriting.chair.checklist import check_documents
from underwriting.classifier.policy import classify_policy
from underwriting.exposure_engine.zones import lookup_pincode
from underwriting.manual_inputs import apply_manual, clean_manual
from underwriting.models import DocumentType, PolicyType
from underwriting.store import CaseStore
from underwriting.tariff_engine.models import EvaluationInputs, MoneyAmount

EAR_PROPOSAL = [
    "Proposal Form",
    "Insured: Sunrise Compressors Ltd",
    "Project type: Air compressors",
    "Project description: Erection of air compressors at a factory",
    "Project location: Ranchi",
    "Pincode: 835205",
    "Risk code: 010102",
    "Sum insured: INR 20000000",
    "Contract value: INR 20000000",
    "Civil works value: INR 2000000",
    "Project duration: 18 months",
    "Testing period: 3 months",
    "Nature of occupancy: Industrial",
    "Escalation: 10%",
    "Third party liability: INR 5000000",
    "Debris removal limit: INR 1000000",
    "Requested covers: 50/50 clause, Deliberate damage, Waiver of subrogation, Marine delay",
]


def money(amount: str) -> MoneyAmount:
    return MoneyAmount(Decimal(amount), "INR")


def ear_case(tmp_path: Path, lines=None, commentator=None):
    store = CaseStore(tmp_path, commentator=commentator)
    case = store.create_case(PolicyType.EAR)
    store.add_document(case.case_id, "proposal.pdf", DocumentType.PROPOSAL, build_pdf(["\n".join(lines or EAR_PROPOSAL)]))
    return store, case.case_id


def line(summary, rule_id: str):
    return next(item for item in summary.premium.lines if item.rule_id == rule_id)


def test_summary_rates_an_ear_case_from_its_documents(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    summary = store.run_underwriting(case_id)
    # Air compressors 2.25 / 0.05 / 0.025 / 0.30; 18 months, 3 months testing: 3.50 per mille.
    assert line(summary, "ear_basic_rate_schedule").premium == "70000"
    # Escalation 10% of 2 crore is 20 lakh; half is charged: 10,00,000 × 3.5 / 1000.
    assert line(summary, "ear_escalation_chargeable_base").premium == "3500"
    assert line(summary, "ear_debris_removal").premium == "3500"
    # 50,00,000 × 3.5 / 1000.
    assert line(summary, "ear_tpl_limit").premium == "17500"
    earthquake = line(summary, "ear_earthquake_additional_premium")
    assert earthquake.included is False
    assert earthquake.status == "NEEDS_REVIEW"
    assert summary.premium.regime == "STANDARD"
    assert summary.premium.total == "94500"
    assert summary.premium.discount_percent is None
    assert summary.zone.zone == "IV"
    assert summary.zone.origin == "pincode list"
    assert summary.tariff.derived_inputs["basic_rate_per_mille"].startswith("3.5")
    assert summary.status == "INFORMATION_INCOMPLETE"
    assert summary.missing_information == ("Confirmation that the risk is located in India",)
    assert "accept" in summary.as_dict()["decision_note"]
    assert store.get_case(case_id).status.value == "UNDERWRITING_REVIEW"


def test_entered_values_replace_extracted_ones_and_are_labelled(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    errors = store.set_manual(
        case_id,
        {"location_in_india": "yes", "excess_multiple": "2", "project_months": "12", "sum_insured": "abc", "unknown": "1"},
    )
    assert errors == {"sum_insured": "Sum insured (INR) must be a number"}
    assert store.get_manual(case_id) == {"location_in_india": "YES", "excess_multiple": "2", "project_months": "12"}
    summary = store.run_underwriting(case_id)
    # 12 months: 2.25 + 0.05 × 10 + 0.30 × 2 = 3.35 per mille on 2 crore.
    basic = line(summary, "ear_basic_rate_schedule")
    assert basic.premium == "67000"
    # A 2 times excess earns 5%.
    assert summary.premium.discount_percent == "5"
    assert basic.after_discount == "63650"
    # Zone IV, industrial: 0.05 per mille on 2 crore for 12 months. No higher-excess discount on this line.
    earthquake = line(summary, "ear_earthquake_additional_premium")
    assert earthquake.premium == "1000"
    assert earthquake.after_discount is None
    assert summary.premium.total == "86927.5"
    assert summary.tariff.manual_inputs == {"location_in_india": "YES", "excess_multiple": "2", "project_months": "12"}
    assert summary.missing_information == ()
    assert summary.status == "REFERRAL_TRIGGERS_PRESENT"
    codes = {reason.code for reason in summary.referral.reasons}
    assert "ADDON_NOT_GENERALLY_GIVEN" in codes
    assert "DOCUMENT_MISSING" in codes


def test_manual_values_are_checked_before_use():
    accepted, errors = clean_manual(
        {
            "tariff_risk_code": "car-007",
            "pincode": "12345",
            "earthquake_zone": "V",
            "earthquake_occupancy": "non industrial",
            "escalation_percent": "-1",
            "project_months": "18.5",
            "third_party_limit": "5,00,000",
        }
    )
    assert accepted == {"tariff_risk_code": "CAR-007", "earthquake_occupancy": "NON_INDUSTRIAL", "third_party_limit": "500000"}
    assert set(errors) == {"pincode", "earthquake_zone", "escalation_percent", "project_months"}
    inputs = EvaluationInputs(blocked={"sum_insured": "CONFLICT"})
    apply_manual(inputs, {"sum_insured": "1000", "excess_multiple": "5", "air_freight_indemnity": "200"})
    assert inputs.sum_insured == money("1000")
    assert inputs.blocked == {}
    assert inputs.normal_excess_multiple == inputs.voluntary_excess_multiple == Decimal("5")
    assert inputs.air_freight_selected is True
    assert inputs.manual == {"sum_insured": "1000", "excess_multiple": "5", "air_freight_indemnity": "200"}


def test_zone_from_documents_and_pincode_list_is_never_chosen_between(tmp_path: Path):
    lines = [item for item in EAR_PROPOSAL if not item.startswith("Pincode")] + ["Pincode: 845401", "Earthquake zone: Zone IV"]
    store, case_id = ear_case(tmp_path, lines)
    summary = store.run_underwriting(case_id)
    assert summary.zone.status == "CONFLICT"
    assert summary.zone.zone is None
    assert "Zone IV" in summary.zone.detail and "Zone II" in summary.zone.detail
    assert line(summary, "ear_earthquake_additional_premium").included is False
    assert any(reason.code == "EARTHQUAKE_ZONE_CONFLICT" for reason in summary.referral.reasons)
    store.set_manual(case_id, {"earthquake_zone": "II", "project_months": "12"})
    settled = store.run_underwriting(case_id)
    assert settled.zone.zone == "II"
    assert settled.zone.origin == "entered by the underwriter"
    # Zone II, industrial: 0.25 per mille on 2 crore.
    assert line(settled, "ear_earthquake_additional_premium").premium == "5000"


def test_pincode_lookup_states():
    assert lookup_pincode("835205").zone == "IV"
    assert lookup_pincode("835 205").status == "OK"
    assert lookup_pincode("999999").status == "NOT_FOUND"
    assert lookup_pincode("12").status == "INVALID"
    import csv

    with open("underwriting/exposure_engine/data/eq_zones.csv", newline="", encoding="utf-8") as handle:
        conflicted = next(row["pincode"] for row in csv.DictReader(handle) if row["status"] == "CONFLICT")
    found = lookup_pincode(conflicted)
    assert found.status == "CONFLICT"
    assert found.zone is None


def test_policy_classification_follows_the_car_jurisdiction_clause():
    mostly_civil = EvaluationInputs(contract_value=money("100"), civil_works_value=money("60"))
    assert classify_policy("CAR", mostly_civil).status == "CONSISTENT"
    discrepancy = classify_policy("EAR", mostly_civil)
    assert discrepancy.status == "DISCREPANCY"
    assert discrepancy.indicated == "CAR"
    half = EvaluationInputs(contract_value=money("100"), civil_works_value=money("50"))
    assert classify_policy("CAR", half).status == "DISCREPANCY"
    assert classify_policy("EAR", half).status == "CONSISTENT"
    unknown = classify_policy("CAR", EvaluationInputs(contract_value=money("100")))
    assert unknown.status == "UNKNOWN"
    assert unknown.indicated == "UNKNOWN"


def test_add_on_matching_uses_the_reference_list_without_guessing(tmp_path: Path):
    assert tokens("T.P.L. cover") == tokens("Third party liability")
    assert best_match("Marine delay", [("Deliberate Damage", {}), ("Escalation Costs", {})]) == (None, ())
    tied, candidates = best_match("Design defect", [("Design defect - DE3", {"a": 1}), ("Design defect - DE4", {"a": 2})])
    assert tied is None
    assert set(candidates) == {"Design defect - DE3", "Design defect - DE4"}
    store, case_id = ear_case(tmp_path)
    summary = store.run_underwriting(case_id)
    by_name = {item.requested: item for item in summary.addons.requested}
    assert by_name["Deliberate damage"].status == "REFERENCE_NOT_AGREED"
    assert by_name["Deliberate damage"].reference["cell"] == "A17"
    assert by_name["Marine delay"].status == "NOT_IN_REFERENCE_LIST"
    assert by_name["50/50 clause"].status == "REFERENCE_AGREED_WITH_TERMS"
    assert by_name["Waiver of subrogation"].tariff_row["group_codes"] == ["A"]
    assert by_name["Third party liability"].origin == "a cover field or input of the case"
    assert summary.addons.large_project is False
    assert summary.addons.extras_per_mille == "0"
    assert "Reference only" in summary.addons.reference_note


def test_large_project_uses_the_annex_and_its_single_group_extras(tmp_path: Path):
    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.CAR)
    store.add_document(
        case.case_id,
        "contract.pdf",
        DocumentType.CONTRACT,
        build_pdf(["Contract Agreement\nInsured: Metro Builders\nRequested covers: Waiver of subrogation, Offsite storage"]),
    )
    store.set_manual(
        case.case_id,
        {
            "tariff_risk_code": "CAR-007",
            "sum_insured": "2000000000",
            "contract_value": "2000000000",
            "civil_works_value": "1800000000",
            "project_months": "24",
            "location_in_india": "YES",
            "excess_multiple": "1",
            "escalation_percent": "10",
        },
    )
    summary = store.run_underwriting(case.case_id)
    assert summary.premium.regime == "LARGE_PROJECT"
    # Row CAR-007 for 24 months: 2.00 + 0.03 × 21 = 2.63. Volume discount 10%: 2.367. On Rs 200 crore.
    assert line(summary, "car_large_project_net_rate").premium == "4734000"
    # Two requested covers in group A, and escalation of 10% which the annex also puts in group A:
    # 0.05 + 0.05 + 0.05 per mille on Rs 200 crore.
    assert summary.addons.extras_per_mille == "0.15"
    assert line(summary, "annex_additional_cover_extras").premium == "300000"
    assert summary.premium.total == "5034000"
    assert summary.addons.extras_pending == ()
    assert any(item.code == "LARGE_PROJECT" for item in summary.exposures)
    assert summary.classification.status == "CONSISTENT"


def test_out_of_tariff_and_missing_basics_give_no_total(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    store.set_manual(case_id, {"sum_insured": "20000000000"})
    beyond = store.run_underwriting(case_id)
    assert beyond.premium.regime == "OUT_OF_TARIFF"
    assert beyond.premium.total is None
    assert any(reason.code == "OUT_OF_TARIFF" for reason in beyond.referral.reasons)
    bare = CaseStore(tmp_path / "bare")
    case = bare.create_case(PolicyType.CAR)
    summary = bare.run_underwriting(case.case_id)
    assert summary.status == "INFORMATION_INCOMPLETE"
    assert summary.premium.regime == "UNKNOWN"
    assert summary.premium.total is None
    assert "Sum insured" in summary.missing_information
    assert any(reason.code == "PREMIUM_NOT_RATED" for reason in summary.referral.reasons)


def test_document_checklist_reports_what_is_on_the_case(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    checklist = check_documents(store.get_case(case_id))
    assert checklist.present == ("Duly completed proposal form (EAR Doc!A7)",)
    assert len(checklist.missing) == 5
    assert any("Method statement" in item for item in checklist.not_checkable)


class FakeCommentator:
    def __init__(self) -> None:
        self.briefs: list[dict] = []

    def comment(self, brief: dict) -> Commentary:
        self.briefs.append(brief)
        return Commentary("GENERATED", "A note for the underwriter.", "fake-model", "Generated by a language model.")


def test_model_commentary_is_off_by_default_and_never_changes_a_figure(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    plain = store.run_underwriting(case_id)
    assert plain.commentary.status == "DISABLED"
    assert isinstance(NoCommentator().comment({}), Commentary)
    fake = FakeCommentator()
    other, other_id = ear_case(tmp_path / "other", commentator=fake)
    commented = other.run_underwriting(other_id)
    assert commented.commentary.status == "GENERATED"
    assert commented.premium.as_dict() == plain.premium.as_dict()
    assert commented.referral.as_dict() == plain.referral.as_dict()
    assert commented.status == plain.status
    brief = fake.briefs[0]
    assert json.dumps(brief).find("Sunrise") == -1
    assert "tariff" not in brief
    assert brief["referral_reasons"]


def test_commentary_is_asked_only_when_something_is_ambiguous():
    quiet = {"referral": {"reasons": [{"code": "DOCUMENT_MISSING", "reason": "x", "basis": "y"}]}}
    assert needs_commentary(quiet) is False
    fake = FakeCommentator()
    assert commentary_for(quiet, fake).status == "NOT_NEEDED"
    assert fake.briefs == []
    assert needs_commentary({"referral": {"reasons": [{"code": "FACT_CONFLICT", "reason": "x", "basis": "y"}]}}) is True


def test_claude_commentator_reads_text_and_handles_a_refusal():
    from types import SimpleNamespace

    from underwriting.agents.commentary import MODEL, ClaudeCommentator

    calls = []

    def reply(stop_reason, blocks):
        def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(stop_reason=stop_reason, content=blocks, model=MODEL)

        return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))

    blocks = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text="First.")]
    done = ClaudeCommentator(reply("end_turn", blocks)).comment({"policy_type": "EAR"})
    assert done.status == "GENERATED"
    assert done.text == "First."
    assert calls[0]["model"] == MODEL
    assert json.loads(calls[0]["messages"][0]["content"]) == {"policy_type": "EAR"}
    assert "decision belongs to the underwriter" in calls[0]["system"]
    refused = ClaudeCommentator(reply("refusal", [])).comment({})
    assert refused.status == "REFUSED"
    assert refused.text is None


def test_case_page_and_json_show_the_summary(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    server = serve(store, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def get(path: str):
        with urllib.request.urlopen(base + path) as response:
            return response.status, response.read().decode("utf-8")

    def post(path: str, body: bytes = b""):
        request = urllib.request.Request(base + path, data=body, method="POST")
        request.add_header("Content-Type", "application/x-www-form-urlencoded")
        with urllib.request.urlopen(request) as response:
            return response.status, response.read().decode("utf-8")

    _status, before = get(f"/cases/{case_id}")
    assert 'id="summary-state">The underwriting summary has not been run.</p>' in before
    assert 'id="manual-inputs"' in before
    try:
        get(f"/cases/{case_id}/summary.json")
        raise AssertionError("summary.json must not exist before the run")
    except urllib.error.HTTPError as error:
        assert error.code == 404
    # The form answers with a redirect to the case page, which shows a refused value once.
    status, with_error = post(f"/cases/{case_id}/inputs", b"location_in_india=YES&project_months=12&pincode=1")
    assert status == 200
    assert "a pincode is six digits" in with_error
    assert 'name="project_months" value="12"' in with_error
    _status, again = get(f"/cases/{case_id}")
    assert "a pincode is six digits" not in again
    assert post(f"/cases/{case_id}/underwriting")[0] == 200
    _status, page = get(f"/cases/{case_id}")
    assert 'id="summary-status">REFERRAL_TRIGGERS_PRESENT</span>' in page
    # 12 months: 67,000 basic + 3,350 escalation + 1,000 earthquake + 3,350 debris + 16,750 third party.
    assert 'id="premium-total">INR 91450</span>' in page
    assert 'id="premium-ear_basic_rate_schedule"' in page
    assert 'id="zone-value">IV</span>' in page
    assert 'id="commentary-status">DISABLED</span>' in page
    assert 'id="row-suggestions"' in page
    assert "Air Compressors" in page
    assert 'id="tariff-manual"' in page
    status, raw = get(f"/cases/{case_id}/summary.json")
    body = json.loads(raw)
    assert status == 200
    assert body["premium"]["total"] == "91450"
    assert body["tariff"]["manual_inputs"] == {"location_in_india": "YES", "project_months": "12"}
    assert body["ai_commentary"]["status"] == "DISABLED"
    server.shutdown()


def test_annex_tiers_match_the_limits_printed_in_both_tariffs():
    from underwriting.addon_engine.engine import TIERS, _annex

    expected_text = {
        "f)": ("50 lacs", "10 Crs", "25 Crs"),
        "i)": ("10 cr", "25 Cr"),
        "k)": ("10%", "50%"),
        "r)": ("10Cr", "30 Cr"),
        "d)": ("10%", "50%", "full SI"),
        "m)": ("30%",),
    }
    for policy in ("CAR", "EAR"):
        rows = {row["letter"]: row for row in _annex()[policy]["rows"]}
        for letter, (_name, _kind, tiers) in TIERS.items():
            row = rows[letter]
            printed_codes = [code for code in row["group_codes"] if code != "--"]
            assert [code for _bound, code in tiers] == printed_codes, (policy, letter)
            for figure in expected_text[letter]:
                assert figure in row["limits"], (policy, letter, figure)


def test_annex_tier_is_taken_from_the_limit_on_the_case():
    from underwriting.addon_engine.engine import resolve_tier

    crore = Decimal("10000000")

    def debris(amount: Decimal):
        return resolve_tier("f)", EvaluationInputs(debris_limit=MoneyAmount(amount, "INR")))[0]

    # Upto Rs.50 lacs: O. Above 50 lacs and upto Rs.10 Crs: A. Above 10 and upto 25 Crs: B. Above 25 Crs: C.
    assert debris(Decimal("5000000")) == "O"
    assert debris(Decimal("5000001")) == "A"
    assert debris(10 * crore) == "A"
    assert debris(25 * crore) == "B"
    assert debris(26 * crore) == "C"
    assert resolve_tier("k)", EvaluationInputs(escalation_percent=Decimal("10")))[0] == "A"
    assert resolve_tier("k)", EvaluationInputs(escalation_percent=Decimal("30")))[0] == "B"
    beyond, why = resolve_tier("k)", EvaluationInputs(escalation_percent=Decimal("60")))
    assert beyond is None and "above the highest tier" in why
    assert resolve_tier("i)", EvaluationInputs(requested_tpl=MoneyAmount(30 * crore, "INR")))[0] is None
    assert resolve_tier("f)", EvaluationInputs())[0] is None
    assert resolve_tier("a)", EvaluationInputs(surrounding_limit=MoneyAmount(crore, "INR")))[0] is None
    assert resolve_tier("f)", EvaluationInputs(debris_limit=MoneyAmount(crore, "USD")))[0] is None


def test_large_project_adds_the_tiered_extras_the_case_settles(tmp_path: Path):
    store = CaseStore(tmp_path)
    case = store.create_case(PolicyType.CAR)
    store.add_document(case.case_id, "contract.pdf", DocumentType.CONTRACT, build_pdf(["Contract Agreement"]))
    store.set_manual(
        case.case_id,
        {
            "tariff_risk_code": "CAR-007",
            "sum_insured": "2000000000",
            "project_months": "24",
            "location_in_india": "YES",
            "excess_multiple": "1",
            "escalation_percent": "10",
            "debris_removal_limit": "200000000",
            "third_party_limit": "50000000",
        },
    )
    summary = store.run_underwriting(case.case_id)
    by_name = {item.requested: item for item in summary.addons.requested}
    # Escalation 10%: group A, 0.05. Debris Rs 20 crore: group B, 0.10. Third party Rs 5 crore: group A, 0.05.
    assert by_name["Escalation costs"].extra_rate_per_mille == "0.05"
    assert by_name["Removal of debris"].extra_rate_per_mille == "0.10"
    assert by_name["Third party liability"].extra_rate_per_mille == "0.05"
    assert summary.addons.extras_per_mille == "0.20"
    assert summary.addons.extras_pending == ()
    lines = {line.rule_id: line for line in summary.premium.lines}
    # 0.20 per mille on Rs 200 crore.
    assert lines["annex_additional_cover_extras"].premium == "400000"


def test_a_summary_is_worked_out_again_after_a_restart(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    before = store.run_underwriting(case_id).as_dict()
    history = list(store.get_case(case_id).history)
    fresh = CaseStore(tmp_path)
    assert fresh.get_summary(case_id).as_dict() == before
    assert fresh.get_analysis(case_id) is not None
    assert fresh.get_tariff(case_id) is not None
    # Rebuilding records nothing: the result is the one already in the history.
    assert fresh.get_case(case_id).history == history


def test_a_summary_cleared_by_new_inputs_is_not_rebuilt_after_a_restart(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    store.run_underwriting(case_id)
    store.set_manual(case_id, {"project_months": "24"})
    fresh = CaseStore(tmp_path)
    assert fresh.get_summary(case_id) is None
    assert fresh.get_analysis(case_id) is not None


def test_a_changed_result_after_a_restart_is_recorded(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    store.run_underwriting(case_id)
    case = store.get_case(case_id)
    case.headline["premium_total"] = "INR 1"
    store._save()
    fresh = CaseStore(tmp_path)
    summary = fresh.get_summary(case_id)
    reloaded = fresh.get_case(case_id)
    assert reloaded.headline["premium_total"] == f"INR {summary.premium.total}"
    assert reloaded.history[-1].action == "SUMMARY_RECALCULATED"
    assert reloaded.history[-1].detail.endswith(f"(was {summary.status}; total INR 1)")


def test_the_civil_works_share_is_shown_to_two_decimals():
    from underwriting.classifier.policy import shown_percent

    assert shown_percent(Decimal("96.774193548387096774193548839")) == "96.77"
    assert shown_percent(Decimal("60")) == "60"
    assert shown_percent(Decimal("62.50")) == "62.50"
    # Rounding would show 50.00 for a share just above half, so the exact figure stays.
    assert shown_percent(Decimal("50.004")) == "50.004"


def test_a_long_party_name_is_shortened_at_a_word_on_the_dashboard():
    from types import SimpleNamespace

    from underwriting.document_intelligence.models import FieldStatus
    from underwriting.store import _shown

    long = "Northvale Housing Development Authority, 12 Civic Centre Road, Ranchi 834001. Housing board."
    shown = _shown(SimpleNamespace(status=FieldStatus.EXTRACTED, value=long))
    assert shown == "Northvale Housing Development Authority, 12 Civic Centre Road, Ranchi 834001…"
    assert len(shown) <= 80
