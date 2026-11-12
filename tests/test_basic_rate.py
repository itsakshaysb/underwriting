from decimal import Decimal

from underwriting.tariff_engine.decimals import CRORE
from underwriting.tariff_engine.engine import evaluate
from underwriting.tariff_engine.models import EvaluationInputs, MoneyAmount


def money(amount: str, currency: str = "INR") -> MoneyAmount:
    return MoneyAmount(Decimal(amount), currency)


def one(policy: str, rule_id: str, **values):
    run = evaluate(policy, EvaluationInputs(**values), requested=(rule_id,))
    return run.results[0]


def test_car_basic_rate_adds_the_monthly_rate_beyond_three_months():
    # Row 014043: minimum 2.00 for the first 3 months, 0.03 per month after.
    # 18 months: 2.00 + 0.03 × 15 = 2.45 per mille. 5,00,00,000 × 2.45 / 1000 = 1,22,500.
    outcome = one(
        "CAR",
        "car_basic_rate_schedule",
        tariff_risk_code="014043",
        sum_insured=money("50000000"),
        duration_count=18,
        duration_unit="month",
    )
    assert outcome.status == "SUCCESS"
    assert Decimal(outcome.rate) == Decimal("2.45")
    assert outcome.rate_unit == "per_mille"
    assert Decimal(outcome.premium) == Decimal("122500")
    assert outcome.source["document"] == "master-files/CAR.DOC"
    assert outcome.source["page"] == 32
    assert "014043" in outcome.source["excerpt"]
    assert "normal minimum 5000" in outcome.excess


def test_car_basic_rate_within_three_months_is_the_minimum_rate():
    for months in (1, 3):
        outcome = one(
            "CAR",
            "car_basic_rate_schedule",
            tariff_risk_code="CAR-007",
            sum_insured=money("10000000"),
            duration_count=months,
            duration_unit="month",
        )
        assert Decimal(outcome.rate) == Decimal("2.00")
        # 1,00,00,000 × 2.00 / 1000.
        assert Decimal(outcome.premium) == Decimal("20000")
    four = one(
        "CAR",
        "car_basic_rate_schedule",
        tariff_risk_code="CAR-007",
        sum_insured=money("10000000"),
        duration_count=4,
        duration_unit="month",
    )
    assert Decimal(four.rate) == Decimal("2.03")
    years = one(
        "CAR",
        "car_basic_rate_schedule",
        tariff_risk_code="CAR-007",
        sum_insured=money("10000000"),
        duration_count=1,
        duration_unit="year",
    )
    # 12 months: 2.00 + 0.03 × 9.
    assert Decimal(years.rate) == Decimal("2.27")


def test_ear_basic_rate_uses_all_four_rate_columns():
    # Row 010102 Air Compressors: 2.25, 0.05, 0.025, 0.30.
    # 18 months with 3 months of testing:
    # 2.25 + 0.05 × 10 + 0.025 × 6 + 0.30 × 2 = 3.50 per mille.
    outcome = one(
        "EAR",
        "ear_basic_rate_schedule",
        tariff_risk_code="010102",
        sum_insured=money("20000000"),
        duration_count=18,
        duration_unit="month",
        testing_count=3,
        testing_unit="month",
    )
    assert outcome.status == "SUCCESS"
    assert Decimal(outcome.rate) == Decimal("3.50")
    # 2,00,00,000 × 3.50 / 1000.
    assert Decimal(outcome.premium) == Decimal("70000")
    assert outcome.source["page"] == 44
    assert "testing period minimum 30000" in outcome.excess


def test_ear_first_two_months_take_column_four_even_without_testing():
    for months, testing in ((1, 0), (2, 1), (2, 0)):
        outcome = one(
            "EAR",
            "ear_basic_rate_schedule",
            tariff_risk_code="010102",
            sum_insured=money("10000000"),
            duration_count=months,
            duration_unit="month",
            testing_count=testing,
            testing_unit="month",
        )
        assert Decimal(outcome.rate) == Decimal("2.25"), (months, testing)
    seven = one(
        "EAR",
        "ear_basic_rate_schedule",
        tariff_risk_code="010102",
        sum_insured=money("10000000"),
        duration_count=7,
        duration_unit="month",
        testing_count=28,
        testing_unit="day",
    )
    # 2.25 + 0.05 × 5; a testing period of 28 days or fewer is within the first testing month.
    assert Decimal(seven.rate) == Decimal("2.50")


def test_ear_testing_period_problems_do_not_price():
    base = dict(tariff_risk_code="010102", sum_insured=money("10000000"), duration_count=6, duration_unit="month")
    missing = one("EAR", "ear_basic_rate_schedule", **base)
    assert missing.status == "MISSING_INPUT"
    assert "testing_period" in missing.missing_inputs
    longer = one("EAR", "ear_basic_rate_schedule", testing_count=7, testing_unit="month", **base)
    assert longer.status == "INVALID_INPUT"
    days = one("EAR", "ear_basic_rate_schedule", testing_count=45, testing_unit="day", **base)
    assert days.status == "NEEDS_REVIEW"
    for outcome in (missing, longer, days):
        assert "premium" not in outcome.as_dict()


def test_basic_rate_needs_a_row_a_sum_insured_and_a_period_in_months():
    missing = one("CAR", "car_basic_rate_schedule", sum_insured=money("10000000"))
    assert missing.status == "MISSING_INPUT"
    assert set(missing.missing_inputs) == {"tariff_risk_code", "project_duration"}
    unknown = one(
        "CAR",
        "car_basic_rate_schedule",
        tariff_risk_code="000000",
        sum_insured=money("10000000"),
        duration_count=6,
        duration_unit="month",
    )
    assert unknown.status == "INVALID_INPUT"
    days = one(
        "CAR",
        "car_basic_rate_schedule",
        tariff_risk_code="014043",
        sum_insured=money("10000000"),
        duration_count=200,
        duration_unit="day",
    )
    assert days.status == "NEEDS_REVIEW"
    dollars = one(
        "CAR",
        "car_basic_rate_schedule",
        tariff_risk_code="014043",
        sum_insured=money("10000000", "USD"),
        duration_count=6,
        duration_unit="month",
    )
    assert dollars.status == "NEEDS_REVIEW"
    for outcome in (missing, unknown, days, dollars):
        assert "premium" not in outcome.as_dict()


def test_a_row_that_refers_elsewhere_is_not_rated():
    outcome = one(
        "EAR",
        "ear_basic_rate_schedule",
        tariff_risk_code="073310D",
        sum_insured=money("10000000"),
        duration_count=6,
        duration_unit="month",
        testing_count=1,
        testing_unit="month",
    )
    assert outcome.status == "NEEDS_REVIEW"
    assert "TAC" in outcome.review_reasons[0]
    assert "premium" not in outcome.as_dict()
    car_rule_on_ear = one("EAR", "car_basic_rate_schedule", tariff_risk_code="014043")
    assert car_rule_on_ear.status == "RULE_NOT_FOUND"


def test_a_provisional_rate_is_rated_with_a_warning():
    outcome = one(
        "CAR",
        "car_basic_rate_schedule",
        tariff_risk_code="211137",
        sum_insured=money("10000000"),
        duration_count=3,
        duration_unit="month",
    )
    assert outcome.status == "SUCCESS"
    assert Decimal(outcome.rate) == Decimal("5.00")
    assert any("provisional" in line for line in outcome.warnings)


def test_covers_charged_at_the_basic_rate_use_the_schedule_rate():
    inputs = dict(
        tariff_risk_code="014043",
        sum_insured=money("40000000"),
        duration_count=3,
        duration_unit="month",
        escalation_percent=Decimal("10"),
        debris_limit=money("1000000"),
        surrounding_limit=money("2000000"),
        requested_tpl=money("5000000"),
    )
    # Basic rate 2.00 per mille.
    escalation = one("CAR", "car_escalation_chargeable_base", **inputs)
    # Chargeable base Rs 20 lakh × 2.00 / 1000.
    assert Decimal(escalation.chargeable_base) == Decimal("2000000")
    assert Decimal(escalation.premium) == Decimal("4000")
    debris = one("CAR", "car_debris_removal", **inputs)
    # 10,00,000 × 2.00 / 1000.
    assert debris.status == "SUCCESS"
    assert Decimal(debris.premium) == Decimal("2000")
    surrounding = one("CAR", "car_surrounding_property", **inputs)
    # 20,00,000 × (50% of 2.00) / 1000.
    assert Decimal(surrounding.rate) == Decimal("1.00")
    assert Decimal(surrounding.premium) == Decimal("2000")
    liability = one("CAR", "car_tpl_limit", **inputs)
    # 50,00,000 × 2.00 / 1000, within the Rs 1 crore tariff limit.
    assert liability.status == "SUCCESS"
    assert Decimal(liability.premium) == Decimal("10000")
    for outcome in (escalation, debris, surrounding, liability):
        assert any("computed from the rate schedule row" in line for line in outcome.warnings)


def test_covers_at_the_basic_rate_are_not_priced_without_one():
    debris = one("CAR", "car_debris_removal", sum_insured=money("40000000"), debris_limit=money("1000000"))
    assert debris.status == "MISSING_INPUT"
    assert "basic_rate" in debris.missing_inputs
    not_asked = one("EAR", "ear_debris_removal", sum_insured=money("40000000"))
    assert not_asked.status == "MISSING_INPUT"
    assert not_asked.missing_inputs == ("debris_removal_limit",)
    escalation = one("CAR", "car_escalation_chargeable_base", sum_insured=money("40000000"), escalation_percent=Decimal("10"))
    assert escalation.status == "SUCCESS"
    assert "premium" not in escalation.as_dict()


def test_large_project_takes_the_schedule_rate_into_the_annex_order():
    # Sum insured Rs 200 crore, row 014043 for 3 months: basic 2.00.
    # Volume discount 10%: 1.80. Excess at the tariff minimum: no further discount.
    # Premium 200,00,00,000 × 1.80 / 1000 = 36,00,000.
    inputs = dict(
        tariff_risk_code="014043",
        sum_insured=money(str(200 * CRORE)),
        duration_count=3,
        duration_unit="month",
        voluntary_excess_multiple=Decimal("1"),
    )
    basic = one("CAR", "car_basic_rate_schedule", **inputs)
    assert basic.status == "SUCCESS"
    assert Decimal(basic.rate) == Decimal("2.00")
    assert "premium" not in basic.as_dict()
    net = one("CAR", "car_large_project_net_rate", **inputs)
    assert net.status == "SUCCESS"
    assert Decimal(net.rate) == Decimal("1.80")
    assert Decimal(net.premium) == Decimal("3600000")
    assert any("computed from the rate schedule row" in line for line in net.warnings)
    debris = one("CAR", "car_debris_removal", debris_limit=money("1000000"), **inputs)
    assert debris.status == "NOT_APPLICABLE"
    entered = one(
        "CAR",
        "car_large_project_net_rate",
        sum_insured=money(str(200 * CRORE)),
        basic_rate_per_mille=Decimal("3"),
        voluntary_excess_multiple=Decimal("2"),
    )
    assert any("entered by a person" in line for line in entered.warnings)


def _with_option(rule_id: str, key: str, value):
    import copy

    from underwriting.tariff_engine.rule_loader import load_rules

    changed = []
    for rule in load_rules():
        if rule.rule_id == rule_id:
            factors = copy.deepcopy(rule.rate_or_factor or {})
            factors[key] = value
            rule = rule.__class__(**{**rule.__dict__, "rate_or_factor": factors})
        changed.append(rule)
    return tuple(changed)


def test_earthquake_beyond_twelve_months_is_a_switch_that_is_off_by_default():
    inputs = EvaluationInputs(
        sum_insured=money("20000000"),
        earthquake_zone="II",
        earthquake_occupancy="INDUSTRIAL",
        duration_count=18,
        duration_unit="month",
    )
    default = evaluate("EAR", inputs, requested=("ear_earthquake_additional_premium",)).results[0]
    assert default.status == "NEEDS_REVIEW"
    assert "premium" not in default.as_dict()
    rules = _with_option("ear_earthquake_additional_premium", "beyond_full_period", "PRO_RATA")
    switched = evaluate("EAR", inputs, rules=rules, requested=("ear_earthquake_additional_premium",)).results[0]
    assert switched.status == "SUCCESS"
    # 2,00,00,000 × 0.25 / 1000 × 18/12 = 7,500.
    assert Decimal(switched.premium) == Decimal("7500")
    assert any("pro-rata for the whole period" in line for line in switched.warnings)


def test_testing_days_per_month_is_a_switch_that_is_off_by_default():
    inputs = EvaluationInputs(
        tariff_risk_code="010102",
        sum_insured=money("10000000"),
        duration_count=7,
        duration_unit="month",
        testing_count=45,
        testing_unit="day",
    )
    default = evaluate("EAR", inputs, requested=("ear_basic_rate_schedule",)).results[0]
    assert default.status == "NEEDS_REVIEW"
    rules = _with_option("ear_basic_rate_schedule", "testing_days_per_month", 30)
    switched = evaluate("EAR", inputs, rules=rules, requested=("ear_basic_rate_schedule",)).results[0]
    assert switched.status == "SUCCESS"
    # 45 days is 2 months at 30 days a month or part: 2.25 + 0.05 × 5 + 0.30 × 1 = 2.80.
    assert Decimal(switched.rate) == Decimal("2.80")
    thirty = EvaluationInputs(**{**inputs.__dict__, "testing_count": 30})
    one_month = evaluate("EAR", thirty, rules=rules, requested=("ear_basic_rate_schedule",)).results[0]
    assert Decimal(one_month.rate) == Decimal("2.50")
