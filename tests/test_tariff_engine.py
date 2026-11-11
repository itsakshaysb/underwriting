from decimal import Decimal

import pytest

from underwriting.tariff_engine.discount_calculator import apply_floor
from underwriting.tariff_engine.engine import evaluate, inventory
from underwriting.tariff_engine.models import EvaluationInputs, MoneyAmount
from underwriting.tariff_engine.rule_loader import RuleSchemaError, load_rules, validate_rule

CRORE = Decimal("10000000")


def money(amount: str, currency: str = "INR") -> MoneyAmount:
    return MoneyAmount(Decimal(amount), currency)


def one(policy: str, rule_id: str, **kwargs):
    run = evaluate(policy, EvaluationInputs(**kwargs), requested=(rule_id,))
    assert len(run.results) == 1
    return run.results[0]


def test_loader_separates_car_and_ear_and_rejects_invented_pages():
    rules = load_rules()
    car = [rule.rule_id for rule in rules if rule.policy_type == "CAR"]
    ear = [rule.rule_id for rule in rules if rule.policy_type == "EAR"]
    assert car and ear
    assert set(car).isdisjoint(ear)
    for rule in rules:
        source = rule.source_reference
        if source.page is None:
            assert source.page_source is None
        else:
            assert source.page_source == f"knowledge/tariff/{rule.policy_type}/pages.json"
    sample = {
        "rule_id": "car_fake",
        "policy_type": "CAR",
        "topic": "basic_rate",
        "applicability_conditions": [],
        "required_inputs": [],
        "calculation_method": "recorded_only",
        "rate_or_factor": None,
        "limits": None,
        "excess_conditions": [],
        "discounts_or_loadings": None,
        "exceptions": [],
        "conditions": [],
        "source_reference": {
            "document": "master-files/CAR.DOC",
            "page": 12,
            "section": "invented",
            "excerpt": "not from a paginated conversion",
            "pagination": "none",
        },
        "verification_status": "NEEDS_REVIEW",
        "review_reason": "page was not established",
    }
    with pytest.raises(RuleSchemaError):
        validate_rule(sample)


def test_car_rules_are_not_applied_to_ear():
    run = evaluate("EAR", EvaluationInputs(), requested=("car_storage_excess", "ear_storage_excess"))
    assert run.results[0].status == "RULE_NOT_FOUND"
    assert run.results[0].rule_id == "car_storage_excess"
    assert run.results[1].rule_id == "ear_storage_excess"
    ear_only = evaluate("EAR", EvaluationInputs(location_in_india=True))
    assert all(not rule_id.startswith("car_") for rule_id in ear_only.rules_evaluated)
    car_only = evaluate("CAR", EvaluationInputs())
    assert all(not rule_id.startswith("ear_") for rule_id in car_only.rules_evaluated)


def test_unknown_rule():
    outcome = one("CAR", "car_does_not_exist")
    assert outcome.status == "RULE_NOT_FOUND"
    assert "premium" not in outcome.as_dict()


def test_missing_sum_insured_does_not_use_contract_value():
    outcome = one(
        "EAR",
        "ear_earthquake_additional_premium",
        contract_value=money("10000000"),
        earthquake_zone="I",
        earthquake_occupancy="INDUSTRIAL",
        duration_count=12,
        duration_unit="month",
    )
    assert outcome.status == "MISSING_INPUT"
    assert "sum_insured" in outcome.missing_inputs
    assert "premium" not in outcome.as_dict()


def test_invalid_duration_unit_and_negative_sum_insured():
    invalid_unit = one(
        "EAR",
        "ear_earthquake_additional_premium",
        sum_insured=money("10000000"),
        earthquake_zone="I",
        earthquake_occupancy="INDUSTRIAL",
        duration_count=12,
        duration_unit="week",
    )
    assert invalid_unit.status == "INVALID_INPUT"
    negative = one(
        "EAR",
        "ear_earthquake_additional_premium",
        sum_insured=money("-1"),
        earthquake_zone="I",
        earthquake_occupancy="INDUSTRIAL",
        duration_count=12,
        duration_unit="month",
    )
    assert negative.status == "INVALID_INPUT"
    zero_multiple = one(
        "CAR",
        "car_higher_excess_discount",
        sum_insured=money("1000000"),
        normal_excess_multiple=Decimal("-2"),
        companion_excess_multiple=Decimal("-2"),
    )
    assert zero_multiple.status == "INVALID_INPUT"


def test_ear_earthquake_uses_per_mille_not_percent():
    # 10,000,000 × 0.5 / 1000 = 5,000. Dividing by 100 would be 50,000.
    outcome = one(
        "EAR",
        "ear_earthquake_additional_premium",
        sum_insured=money("10000000"),
        earthquake_zone="I",
        earthquake_occupancy="INDUSTRIAL",
        duration_count=12,
        duration_unit="month",
    )
    assert outcome.status == "SUCCESS"
    assert outcome.rate_unit == "per_mille_per_annum"
    assert Decimal(outcome.premium) == Decimal("5000")
    assert outcome.rate == "0.5"
    assert outcome.source["document"] == "master-files/EAR CAR Addons EQ Rate.xlsx"
    assert outcome.source["page"] is None
    assert "Zone 1 0.5 0.25" in outcome.source["excerpt"]
    assert any("in place of the rates in master-files/EAR.DOC" in item for item in outcome.warnings)
    zone_ii = one(
        "EAR",
        "ear_earthquake_additional_premium",
        sum_insured=money("10000000"),
        earthquake_zone="II",
        earthquake_occupancy="NON_INDUSTRIAL",
        duration_count=6,
        duration_unit="month",
    )
    # Half of 10,000,000 × 0.15 / 1000, the non-industrial Zone II rate.
    assert Decimal(zone_ii.premium) == Decimal("750")
    nil = one(
        "EAR",
        "ear_earthquake_additional_premium",
        sum_insured=money("10000000"),
        earthquake_zone="III",
        earthquake_occupancy="INDUSTRIAL",
        duration_count=12,
        duration_unit="month",
    )
    # 10,000,000 × 0.1 / 1000.
    assert Decimal(nil.premium) == Decimal("1000")
    zone_iv = one(
        "EAR",
        "ear_earthquake_additional_premium",
        sum_insured=money("10000000"),
        earthquake_zone="IV",
        earthquake_occupancy="NON_INDUSTRIAL",
        duration_count=1,
        duration_unit="year",
    )
    # 10,000,000 × 0.05 / 1000.
    assert Decimal(zone_iv.premium) == Decimal("500")


def test_earthquake_rate_follows_the_workbook_table_by_zone_and_occupancy():
    expected = {
        ("I", "INDUSTRIAL"): "0.5",
        ("I", "NON_INDUSTRIAL"): "0.25",
        ("II", "INDUSTRIAL"): "0.25",
        ("II", "NON_INDUSTRIAL"): "0.15",
        ("III", "INDUSTRIAL"): "0.1",
        ("III", "NON_INDUSTRIAL"): "0.1",
        ("IV", "INDUSTRIAL"): "0.05",
        ("IV", "NON_INDUSTRIAL"): "0.05",
    }
    for policy, rule_id in (("EAR", "ear_earthquake_additional_premium"), ("CAR", "car_earthquake_additional_rate")):
        for (zone, occupancy), rate in expected.items():
            outcome = one(
                policy,
                rule_id,
                sum_insured=money("1000000"),
                earthquake_zone=zone,
                earthquake_occupancy=occupancy,
                duration_count=12,
                duration_unit="month",
            )
            assert outcome.status == "SUCCESS", (rule_id, zone, occupancy)
            assert Decimal(outcome.rate) == Decimal(rate)
            # 1,000,000 × rate / 1000.
            assert Decimal(outcome.premium) == Decimal(rate) * 1000


def test_earthquake_needs_the_occupancy_and_does_not_assume_one():
    missing = one(
        "EAR",
        "ear_earthquake_additional_premium",
        sum_insured=money("10000000"),
        earthquake_zone="II",
        duration_count=12,
        duration_unit="month",
    )
    assert missing.status == "MISSING_INPUT"
    assert "earthquake_occupancy" in missing.missing_inputs
    assert "premium" not in missing.as_dict()
    unknown = one(
        "EAR",
        "ear_earthquake_additional_premium",
        sum_insured=money("10000000"),
        earthquake_zone="II",
        earthquake_occupancy="WAREHOUSE",
        duration_count=12,
        duration_unit="month",
    )
    assert unknown.status == "INVALID_INPUT"
    assert "premium" not in unknown.as_dict()


def test_ear_earthquake_period_boundaries():
    base = dict(sum_insured=money("12000"), earthquake_zone="I", earthquake_occupancy="INDUSTRIAL")
    eleven = one("EAR", "ear_earthquake_additional_premium", duration_count=11, duration_unit="month", **base)
    # 12,000 × 0.5 / 1000 × 11/12 = 5.5.
    assert Decimal(eleven.premium) == Decimal("5.5")
    twelve = one("EAR", "ear_earthquake_additional_premium", duration_count=12, duration_unit="month", **base)
    assert Decimal(twelve.premium) == Decimal("6")
    thirteen = one("EAR", "ear_earthquake_additional_premium", duration_count=13, duration_unit="month", **base)
    assert thirteen.status == "NEEDS_REVIEW"
    assert "premium" not in thirteen.as_dict()
    days = one("EAR", "ear_earthquake_additional_premium", duration_count=30, duration_unit="day", **base)
    assert days.status == "NEEDS_REVIEW"
    unknown = one("EAR", "ear_earthquake_additional_premium", duration_count=12, duration_unit="month", sum_insured=money("12000"), earthquake_zone="V", earthquake_occupancy="INDUSTRIAL")
    assert unknown.status == "NEEDS_REVIEW"


def test_car_earthquake_uses_the_workbook_rate_and_stops_past_twelve_months():
    outcome = one(
        "CAR",
        "car_earthquake_additional_rate",
        sum_insured=money("10000000"),
        earthquake_zone="I",
        earthquake_occupancy="NON_INDUSTRIAL",
        duration_count=6,
        duration_unit="month",
    )
    assert outcome.status == "SUCCESS"
    assert outcome.rate_unit == "per_mille_per_annum"
    # 10,000,000 × 0.25 / 1000 × 6/12.
    assert Decimal(outcome.premium) == Decimal("1250")
    assert outcome.source["document"] == "master-files/EAR CAR Addons EQ Rate.xlsx"
    assert any("in place of the rates in master-files/CAR.DOC" in item for item in outcome.warnings)
    longer = one(
        "CAR",
        "car_earthquake_additional_rate",
        sum_insured=money("10000000"),
        earthquake_zone="I",
        earthquake_occupancy="NON_INDUSTRIAL",
        duration_count=18,
        duration_unit="month",
    )
    assert longer.status == "NEEDS_REVIEW"
    assert "premium" not in longer.as_dict()
    assert "CAR tariff" in longer.review_reasons[0]


def test_escalation_chargeable_base_matches_the_worked_example_and_the_cap():
    # 4 crore × 10% = 40 lakh; 50% of 40 lakh = 20 lakh.
    car = one("CAR", "car_escalation_chargeable_base", sum_insured=money("40000000"), escalation_percent=Decimal("10"))
    assert car.status == "SUCCESS"
    assert Decimal(car.chargeable_base) == Decimal("2000000")
    assert "premium" not in car.as_dict()
    exact = one("CAR", "car_escalation_chargeable_base", sum_insured=money("40000000"), escalation_percent=Decimal("50"))
    # Cap equals the request: 2 crore, and the chargeable base is half of that, 1 crore.
    assert Decimal(exact.chargeable_base) == Decimal("10000000")
    below = one("CAR", "car_escalation_chargeable_base", sum_insured=money("40000000"), escalation_percent=Decimal("49.99"))
    assert Decimal(below.chargeable_base) == Decimal("9998000")
    above = one("CAR", "car_escalation_chargeable_base", sum_insured=money("40000000"), escalation_percent=Decimal("60"))
    assert Decimal(above.chargeable_base) == Decimal("10000000")
    amount = one("CAR", "car_escalation_chargeable_base", sum_insured=money("40000000"), escalation_amount=money("4000000"))
    assert Decimal(amount.chargeable_base) == Decimal("2000000")
    ear_amount = one("EAR", "ear_escalation_chargeable_base", sum_insured=money("40000000"), escalation_amount=money("4000000"))
    assert ear_amount.status == "NEEDS_REVIEW"
    assert "premium" not in ear_amount.as_dict()
    ear = one("EAR", "ear_escalation_chargeable_base", sum_insured=money("40000000"), escalation_percent=Decimal("10"))
    assert Decimal(ear.chargeable_base) == Decimal("2000000")
    assert ear.source["document"] == "master-files/EAR.DOC"


def test_storage_excesses_stay_on_their_own_policy():
    car = one("CAR", "car_storage_excess")
    assert Decimal(car.excess) == Decimal("1500")
    assert car.currency == "INR"
    below = one("EAR", "ear_storage_excess", claim_amount=money("49999"))
    assert Decimal(below.excess) == Decimal("5000")
    exact = one("EAR", "ear_storage_excess", claim_amount=money("50000"))
    assert Decimal(exact.excess) == Decimal("5000")
    above = one("EAR", "ear_storage_excess", claim_amount=money("50001"))
    assert Decimal(above.excess) == Decimal("5000.1")
    missing = one("EAR", "ear_storage_excess")
    assert missing.status == "MISSING_INPUT"
    testing = one("EAR", "ear_storage_excess", claim_amount=money("80000"), claim_during_testing=True)
    assert testing.status == "NEEDS_REVIEW"
    assert "excess" not in testing.as_dict()
    foreign = one("EAR", "ear_storage_excess", claim_amount=money("80000", "USD"))
    assert foreign.status == "NEEDS_REVIEW"


def test_higher_excess_discount_uses_only_stated_steps():
    def discount(multiple: str, companion: str | None = None):
        return one(
            "CAR",
            "car_higher_excess_discount",
            sum_insured=money("1000000000"),
            normal_excess_multiple=Decimal(multiple),
            companion_excess_multiple=Decimal(companion or multiple),
            subject_premium=money("10000"),
        )

    assert discount("1.99").status == "NEEDS_REVIEW"
    at_two = discount("2")
    assert at_two.status == "SUCCESS"
    assert Decimal(at_two.rate) == Decimal("5")
    assert Decimal(at_two.intermediates["discount_amount"]) == Decimal("500")
    assert discount("3").status == "NEEDS_REVIEW"
    assert Decimal(discount("100").rate) == Decimal("50")
    assert Decimal(discount("100.01").rate) == Decimal("55")
    assert discount("2", "5").status == "NEEDS_REVIEW"
    above_scope = one(
        "CAR",
        "car_higher_excess_discount",
        sum_insured=money("1000000001"),
        normal_excess_multiple=Decimal("2"),
        companion_excess_multiple=Decimal("2"),
    )
    assert above_scope.status == "NOT_APPLICABLE"
    ear = one(
        "EAR",
        "ear_higher_excess_discount",
        sum_insured=money("5000000"),
        normal_excess_multiple=Decimal("5"),
        companion_excess_multiple=Decimal("5"),
    )
    assert Decimal(ear.rate) == Decimal("10")
    assert "testing period" in ear.source["excerpt"]


def test_large_project_order_bands_and_floor():
    def net(sum_insured: str, voluntary: str = "2", basic: str = "1"):
        return one(
            "EAR",
            "ear_large_project_net_rate",
            sum_insured=money(sum_insured),
            basic_rate_per_mille=Decimal(basic),
            voluntary_excess_multiple=Decimal(voluntary),
        )

    at_100 = net(str(100 * CRORE))
    assert at_100.status == "NOT_APPLICABLE"
    just_above = net(str(100 * CRORE + 1))
    # 1 × (1 − 0.10) = 0.9, then × (1 − 0.05) = 0.855. Floor is 0.30.
    assert Decimal(just_above.rate) == Decimal("0.855")
    assert Decimal(just_above.intermediates["after_volume"]) == Decimal("0.9")
    assert Decimal(just_above.intermediates["after_voluntary"]) == Decimal("0.855")
    assert just_above.intermediates["floor_applied"] is False
    source_text = just_above.source["excerpt"] + " ".join(just_above.source.get("excerpts", []))
    assert "22 ½" in source_text
    assert net(str(350 * CRORE)).inputs["volume_discount_percent"] == "10"
    assert net(str(350 * CRORE + 1)).inputs["volume_discount_percent"] == "15"
    assert net(str(700 * CRORE)).inputs["volume_discount_percent"] == "15"
    assert net(str(700 * CRORE + 1)).inputs["volume_discount_percent"] == "22.5"
    top = net(str(1500 * CRORE), voluntary="101")
    # 1 × (1 − 0.225) × (1 − 0.55) = 0.34875, still above the 30% floor.
    assert Decimal(top.rate) == Decimal("0.34875")
    assert top.intermediates["floor_applied"] is False
    assert net(str(1500 * CRORE + 1)).status == "NEEDS_REVIEW"
    between = net(str(200 * CRORE), voluntary="3")
    assert between.status == "NEEDS_REVIEW"
    car = one(
        "CAR",
        "car_large_project_net_rate",
        sum_insured=money(str(200 * CRORE)),
        basic_rate_per_mille=Decimal("1"),
        voluntary_excess_multiple=Decimal("2"),
    )
    assert car.source["document"] == "master-files/CAR.DOC"
    assert Decimal(car.rate) == Decimal("0.855")


def test_floor_clause_raises_a_rate_that_is_below_it():
    # The published volume and voluntary steps do not themselves fall below 30% of basic.
    # This checks the floor sentence on a net rate that is already below that share.
    net, floor, applied = apply_floor(Decimal("0.20"), Decimal("1"), Decimal("30"))
    assert applied is True
    assert net == floor == Decimal("0.30")


def test_claims_adjustment_boundaries_and_forty_percent_floor():
    def adjusted(ratio: str, sum_insured: str = str(100 * CRORE + 1)):
        return one(
            "CAR",
            "car_claims_extension_adjustment",
            sum_insured=money(sum_insured),
            claims_ratio_percent=Decimal(ratio),
            extension_rate_per_mille=Decimal("1"),
            basic_rate_per_mille=Decimal("1"),
        )

    assert adjusted("10", str(100 * CRORE)).status == "INELIGIBLE"
    assert Decimal(adjusted("10").rate) == Decimal("0.80")
    assert Decimal(adjusted("10.01").rate) == Decimal("0.85")
    assert Decimal(adjusted("30").rate) == Decimal("0.85")
    assert Decimal(adjusted("30.01").rate) == Decimal("0.90")
    assert Decimal(adjusted("60").rate) == Decimal("0.90")
    assert Decimal(adjusted("60.01").rate) == Decimal("1")
    assert Decimal(adjusted("100").rate) == Decimal("1")
    assert Decimal(adjusted("100.01").rate) == Decimal("1.10")
    assert Decimal(adjusted("200").rate) == Decimal("1.10")
    assert Decimal(adjusted("200.01").rate) == Decimal("1.20")
    assert Decimal(adjusted("300").rate) == Decimal("1.20")
    assert Decimal(adjusted("300.01").rate) == Decimal("1.30")
    assert adjusted("10").intermediates["floor_applied"] is False


def test_air_freight_and_customs_percentages():
    air = one(
        "CAR",
        "car_air_freight",
        air_freight_selected=True,
        indemnity_amount=money("200000"),
        incurred_amount=money("8000"),
    )
    assert Decimal(air.premium) == Decimal("10000")
    assert Decimal(air.excess) == Decimal("400")
    assert air.rate_unit == "percent"
    duty = one(
        "EAR",
        "ear_additional_customs_duty",
        customs_selected=True,
        customs_amount=money("100000"),
        customs_incurred=money("10000"),
    )
    assert Decimal(duty.premium) == Decimal("2000")
    assert Decimal(duty.excess) == Decimal("500")
    assert "cannot be reinstated" in duty.source["excerpt"]
    declined = one("CAR", "car_air_freight", air_freight_selected=False, indemnity_amount=money("200000"), incurred_amount=money("8000"))
    assert declined.status == "NOT_APPLICABLE"


def test_tpl_limits_around_ten_crore():
    ten = 10 * CRORE
    under = one("CAR", "car_tpl_limit", sum_insured=money(str(ten - 1)))
    exact = one("CAR", "car_tpl_limit", sum_insured=money(str(ten)))
    assert Decimal(under.limit) == Decimal(CRORE)
    assert Decimal(exact.limit) == Decimal(CRORE)
    missing = one("EAR", "ear_tpl_limit", sum_insured=money(str(ten + 1)))
    assert missing.status == "MISSING_INPUT"
    assert "erected_value" in missing.missing_inputs
    capped = one(
        "EAR",
        "ear_tpl_limit",
        sum_insured=money(str(ten + 1)),
        erected_value=money(str(200 * CRORE)),
    )
    assert Decimal(capped.limit) == Decimal(ten)
    partial = one(
        "CAR",
        "car_tpl_limit",
        sum_insured=money(str(ten + 1)),
        erected_value=money(str(5 * CRORE)),
    )
    assert Decimal(partial.limit) == Decimal("5000000")
    over = one(
        "CAR",
        "car_tpl_limit",
        sum_insured=money(str(ten)),
        requested_tpl=money(str(CRORE + 1)),
    )
    assert over.status == "NEEDS_REVIEW"
    assert "premium" not in over.as_dict()


def test_car_eligibility_threshold_and_ear_does_not_use_it():
    half = one(
        "CAR",
        "car_jurisdiction",
        contract_value=money("100"),
        civil_works_value=money("50"),
        location_in_india=True,
    )
    assert half.status == "INELIGIBLE"
    below = one(
        "CAR",
        "car_jurisdiction",
        contract_value=money("100"),
        civil_works_value=money("49.99"),
        location_in_india=True,
    )
    assert below.status == "INELIGIBLE"
    above = one(
        "CAR",
        "car_jurisdiction",
        contract_value=money("100"),
        civil_works_value=money("50.01"),
        location_in_india=True,
    )
    assert above.status == "SUCCESS"
    blocked = evaluate(
        "CAR",
        EvaluationInputs(
            contract_value=money("100"),
            civil_works_value=money("50"),
            location_in_india=True,
            sum_insured=money("40000000"),
            escalation_percent=Decimal("10"),
        ),
        requested=("car_jurisdiction", "car_escalation_chargeable_base"),
    )
    assert blocked.calculation_status == "INELIGIBLE"
    escalation = blocked.results[1]
    assert escalation.status == "INELIGIBLE"
    assert "chargeable_base" not in escalation.as_dict()
    ear = evaluate(
        "EAR",
        EvaluationInputs(
            contract_value=money("100"),
            civil_works_value=money("10"),
            location_in_india=True,
            sum_insured=money("10000000"),
            earthquake_zone="I",
        earthquake_occupancy="INDUSTRIAL",
            duration_count=12,
            duration_unit="month",
        ),
        requested=("ear_jurisdiction", "ear_earthquake_additional_premium"),
    )
    assert ear.results[0].status == "SUCCESS"
    assert Decimal(ear.results[1].premium) == Decimal("5000")
    abroad = one("EAR", "ear_jurisdiction", location_in_india=False)
    assert abroad.status == "INELIGIBLE"


def test_unverified_and_unclear_rules_do_not_price():
    groups = inventory()
    assert "ear_earthquake_additional_premium" in groups["verified"]
    assert "car_earthquake_additional_rate" in groups["verified"]
    assert "car_earthquake_first_loss" in groups["needs_review"]
    assert "car_basic_rate_schedule" in groups["verified"]
    assert groups["source_unclear"] == []
    assert "ear_marine_duty" in groups["not_implemented"]
    storage = one("EAR", "ear_storage_rate", sum_insured=money("10000000"))
    assert storage.status == "NEEDS_REVIEW"
    assert storage.verification_status == "NEEDS_REVIEW"
    assert "premium" not in storage.as_dict()
    basic = one("CAR", "car_basic_rate_schedule")
    assert basic.status == "MISSING_INPUT"
    assert "tariff_risk_code" in basic.missing_inputs
    assert "premium" not in basic.as_dict()
    duty = one("EAR", "ear_marine_duty")
    assert duty.status == "NOT_IMPLEMENTED"
    assert duty.verification_status == "NOT_IMPLEMENTED"
    full = evaluate(
        "EAR",
        EvaluationInputs(
            location_in_india=True,
            sum_insured=money("10000000"),
            earthquake_zone="I",
        earthquake_occupancy="INDUSTRIAL",
            duration_count=12,
            duration_unit="month",
        ),
    )
    assert full.calculation_status == "PARTIAL"
    assert full.calculation_status != "SUCCESS"


def test_ten_crore_per_mille_is_not_one_percent():
    from underwriting.tariff_engine.rate_calculator import per_mille_amount, percent_amount

    # ₹10,00,00,000 is 100,000,000. One per mille is 100,000. One percent is 1,000,000.
    # The Zone I industrial rate is 0.5 per mille, so the premium is half of one per mille.
    base = Decimal("100000000")
    per_mille = per_mille_amount(base, Decimal("1"), Decimal("1"))
    percent = percent_amount(base, Decimal("1"))
    assert per_mille == Decimal("100000")
    assert percent == Decimal("1000000")
    outcome = one(
        "EAR",
        "ear_earthquake_additional_premium",
        sum_insured=money("100000000"),
        earthquake_zone="I",
        earthquake_occupancy="INDUSTRIAL",
        duration_count=12,
        duration_unit="month",
    )
    assert Decimal(outcome.premium) == per_mille / 2
    assert outcome.rate_unit == "per_mille_per_annum"
    assert outcome.policy_type == "EAR"
    assert outcome.topic == "earthquake"
    assert outcome.verification_status == "VERIFIED"


def test_zero_sum_insured_is_invalid_and_zone_three_is_rated():
    zero = one(
        "EAR",
        "ear_earthquake_additional_premium",
        sum_insured=money("0"),
        earthquake_zone="I",
        earthquake_occupancy="INDUSTRIAL",
        duration_count=12,
        duration_unit="month",
    )
    assert zero.status == "INVALID_INPUT"
    nil = one(
        "EAR",
        "ear_earthquake_additional_premium",
        sum_insured=money("100000000"),
        earthquake_zone="III",
        earthquake_occupancy="INDUSTRIAL",
        duration_count=12,
        duration_unit="month",
    )
    # 100,000,000 × 0.1 / 1000.
    assert Decimal(nil.premium) == Decimal("10000")
    negative_rate = one(
        "EAR",
        "ear_large_project_net_rate",
        sum_insured=money(str(200 * CRORE)),
        basic_rate_per_mille=Decimal("-1"),
        voluntary_excess_multiple=Decimal("2"),
    )
    assert negative_rate.status == "INVALID_INPUT"
    zero_claim = one("EAR", "ear_storage_excess", claim_amount=money("0"))
    assert zero_claim.status == "INVALID_INPUT"


def test_conflicting_sum_insured_is_not_replaced_by_contract_value():
    from underwriting.document_intelligence.models import FIELD_LABELS, Fact, FieldStatus, StructuredRisk, not_provided
    from underwriting.document_intelligence.values import Money
    from underwriting.tariff_engine.structured import inputs_from_risk

    values = {name: not_provided() for name, _label in FIELD_LABELS}
    values["sum_insured"] = Fact(None, FieldStatus.CONFLICT, None, ())
    values["contract_value"] = Fact(Money(Decimal("10000000"), "INR"), FieldStatus.EXTRACTED, 0.84, ())
    values["project_duration"] = Fact(
        __import__("underwriting.document_intelligence.values", fromlist=["Duration"]).Duration(12, "month"),
        FieldStatus.EXTRACTED,
        0.84,
        (),
    )
    values["testing_period"] = Fact(
        __import__("underwriting.document_intelligence.values", fromlist=["Duration"]).Duration(30, "day"),
        FieldStatus.EXTRACTED,
        0.84,
        (),
    )
    values["earthquake_zone"] = Fact(
        __import__("underwriting.document_intelligence.values", fromlist=["EarthquakeZone"]).EarthquakeZone("Zone I"),
        FieldStatus.EXTRACTED,
        0.84,
        (),
    )
    inputs = inputs_from_risk(StructuredRisk(**values))
    assert inputs.sum_insured is None
    assert inputs.contract_value is not None
    assert inputs.duration_count == 12
    assert inputs.duration_unit == "month"
    outcome = one(
        "EAR",
        "ear_earthquake_additional_premium",
        sum_insured=inputs.sum_insured,
        contract_value=inputs.contract_value,
        earthquake_zone=inputs.earthquake_zone,
        earthquake_occupancy="INDUSTRIAL",
        duration_count=inputs.duration_count,
        duration_unit=inputs.duration_unit,
        blocked=inputs.blocked,
    )
    assert outcome.status == "NEEDS_REVIEW"
    assert outcome.verification_status == "VERIFIED"
    assert "premium" not in outcome.as_dict()
    assert any("CONFLICT" in reason for reason in outcome.review_reasons)


def test_higher_excess_and_large_project_discount_are_not_both_applied():
    below = evaluate(
        "CAR",
        EvaluationInputs(
            sum_insured=money(str(100 * CRORE)),
            basic_rate_per_mille=Decimal("1"),
            voluntary_excess_multiple=Decimal("2"),
            normal_excess_multiple=Decimal("2"),
            companion_excess_multiple=Decimal("2"),
            subject_premium=money("10000"),
        ),
        requested=("car_higher_excess_discount", "car_large_project_net_rate"),
    )
    assert below.results[0].status == "SUCCESS"
    assert Decimal(below.results[0].intermediates["discount_amount"]) == Decimal("500")
    assert below.results[1].status == "NOT_APPLICABLE"
    above = evaluate(
        "CAR",
        EvaluationInputs(
            sum_insured=money(str(100 * CRORE + 1)),
            basic_rate_per_mille=Decimal("1"),
            voluntary_excess_multiple=Decimal("2"),
            normal_excess_multiple=Decimal("2"),
            companion_excess_multiple=Decimal("2"),
            subject_premium=money("10000"),
        ),
        requested=("car_higher_excess_discount", "car_large_project_net_rate"),
    )
    assert above.results[0].status == "NOT_APPLICABLE"
    assert Decimal(above.results[1].rate) == Decimal("0.855")
    assert above.results[1].intermediates["after_volume"] == "0.9"


def test_cpm_threshold_boundaries_do_not_price_a_premium():
    # 5% of 1 crore is 5 lakh, which is below the Rs 25 lakh cap.
    within = one(
        "CAR",
        "car_cpm",
        sum_insured=money("10000000"),
        cpm_sum_insured=money("500000"),
        cpm_selected=True,
    )
    assert within.status == "SUCCESS"
    assert Decimal(within.limit) == Decimal("500000")
    assert "premium" not in within.as_dict()
    over = one(
        "CAR",
        "car_cpm",
        sum_insured=money("10000000"),
        cpm_sum_insured=money("500001"),
        cpm_selected=True,
    )
    assert over.status == "INELIGIBLE"
    assert "premium" not in over.as_dict()
    # 5% of 100 crore is 5 crore, so the Rs 25 lakh cap binds.
    at_cap = one(
        "EAR",
        "ear_cpm",
        sum_insured=money(str(100 * CRORE)),
        cpm_sum_insured=money("2500000"),
        cpm_selected=True,
    )
    assert at_cap.status == "SUCCESS"
    assert Decimal(at_cap.limit) == Decimal("2500000")
    above_cap = one(
        "EAR",
        "ear_cpm",
        sum_insured=money(str(100 * CRORE)),
        cpm_sum_insured=money("2500001"),
        cpm_selected=True,
    )
    assert above_cap.status == "INELIGIBLE"
    assert above_cap.source["document"] == "master-files/EAR.DOC"
    declined = one("CAR", "car_cpm", cpm_selected=False, sum_insured=money("10000000"), cpm_sum_insured=money("1"))
    assert declined.status == "NOT_APPLICABLE"


def test_ear_fire_excess_bands_and_cap():
    under = one(
        "EAR",
        "ear_fire_protection",
        site_unprotected=True,
        sum_insured=money(str(50 * CRORE - 1)),
        claim_amount=money("1000000"),
        testing_excess=money("40000"),
    )
    # 10% of 1,000,000 is 100,000, above the testing excess and below Rs 2 crore.
    assert Decimal(under.excess) == Decimal("100000")
    at_fifty = one(
        "EAR",
        "ear_fire_protection",
        site_unprotected=True,
        sum_insured=money(str(50 * CRORE)),
        claim_amount=money("1000000"),
        testing_excess=money("40000"),
    )
    # 20% of 1,000,000 is 200,000.
    assert Decimal(at_fifty.excess) == Decimal("200000")
    minimum = one(
        "EAR",
        "ear_fire_protection",
        site_unprotected=True,
        sum_insured=money("10000000"),
        claim_amount=money("100000"),
        testing_excess=money("40000"),
    )
    assert Decimal(minimum.excess) == Decimal("40000")
    capped = one(
        "EAR",
        "ear_fire_protection",
        site_unprotected=True,
        sum_insured=money("10000000"),
        claim_amount=money("300000000"),
        testing_excess=money("40000"),
    )
    assert Decimal(capped.excess) == Decimal("20000000")
    unknown_site = one(
        "EAR",
        "ear_fire_protection",
        sum_insured=money("10000000"),
        claim_amount=money("1000000"),
        testing_excess=money("40000"),
    )
    assert unknown_site.status == "NEEDS_REVIEW"
    assert "excess" not in unknown_site.as_dict()
    car_fire = one("CAR", "car_fire_protection")
    assert car_fire.status == "NEEDS_REVIEW"
    assert "premium" not in car_fire.as_dict()


def test_rule_excerpts_occur_in_the_tariff_files():
    import re
    from pathlib import Path

    def normalize(value: str) -> str:
        text = value.lower().replace("\x96", "-").replace("–", "-").replace("—", "-")
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)
        return re.sub(r"\s+", " ", text)

    documents = {
        "master-files/CAR.DOC": normalize(Path("master-files/CAR.DOC").read_bytes().decode("latin-1", "replace")),
        "master-files/EAR.DOC": normalize(Path("master-files/EAR.DOC").read_bytes().decode("latin-1", "replace")),
    }
    workbook = "master-files/EAR CAR Addons EQ Rate.xlsx"
    for rule in load_rules():
        source = rule.source_reference
        if source.document == workbook:
            continue
        assert normalize(source.excerpt) in documents[source.document], rule.rule_id
        for extra in source.excerpts:
            assert normalize(extra) in documents[source.document], rule.rule_id


def test_source_resolver_keeps_the_excerpt_with_the_result():
    outcome = one("CAR", "car_storage_excess")
    assert outcome.source["section"] == "8. STORAGE RATE AT FABRICATORS PREMISES/WORKSHOP"
    assert "Rs. 1500" in outcome.source["excerpt"]
    assert outcome.source["page"] == 4
    assert outcome.source["page_source"] == "knowledge/tariff/CAR/pages.json"
    assert "LibreOffice PDF conversion" in outcome.source["pagination"]


def test_earthquake_rules_match_the_workbook_cells():
    import openpyxl

    sheet = openpyxl.load_workbook("master-files/EAR CAR Addons EQ Rate.xlsx", read_only=True, data_only=True)["Zone And STFI "]
    cells = [[cell.value for cell in row] for row in sheet.iter_rows(min_row=5, max_row=9, max_col=3)]
    assert [str(value).strip() for value in cells[0][1:]] == ["Industrial", "Non Industrial"]
    table = {}
    for (label, industrial, non_industrial), zone in zip(cells[1:], ("I", "II", "III", "IV")):
        assert label.strip() == f"Zone {('I', 'II', 'III', 'IV').index(zone) + 1}"
        table[zone] = {"INDUSTRIAL": Decimal(str(industrial)), "NON_INDUSTRIAL": Decimal(str(non_industrial))}
    rules = {rule.rule_id: rule for rule in load_rules()}
    for rule_id in ("car_earthquake_additional_rate", "ear_earthquake_additional_premium"):
        rule = rules[rule_id]
        assert rule.source_reference.document == "master-files/EAR CAR Addons EQ Rate.xlsx"
        zones = {
            zone: {name: Decimal(rate) for name, rate in rates.items()}
            for zone, rates in rule.rate_or_factor["zones"].items()
        }
        assert zones == table
