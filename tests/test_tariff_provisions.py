"""Provisions the tariff states plainly: the earthquake excess discount and opt-out, glass breakage, cross liability,
express freight, catalyst during hot testing, the excess for Acts of God perils, and three more annex tiers."""

from decimal import Decimal

from underwriting.addon_engine.engine import SURROUNDING_TIERS, _annex, resolve_tier
from underwriting.document_intelligence.models import Cell
from underwriting.document_intelligence.proposal_form import read_form
from underwriting.tariff_engine.decimals import CRORE
from underwriting.tariff_engine.engine import evaluate
from underwriting.tariff_engine.models import EvaluationInputs, MoneyAmount


def money(amount) -> MoneyAmount:
    return MoneyAmount(Decimal(str(amount)), "INR")


def one(policy: str, rule_id: str, **values):
    return evaluate(policy, EvaluationInputs(**values), requested=(rule_id,)).results[0]


def test_earthquake_excess_discount_follows_the_scale_on_the_earthquake_premium_alone():
    ear = one("EAR", "ear_earthquake_excess_discount", earthquake_excess_multiple=Decimal("5"), sum_insured=money("20000000"))
    assert ear.status == "SUCCESS"
    assert Decimal(ear.rate) == Decimal("10")
    assert one("EAR", "ear_earthquake_excess_discount", earthquake_excess_multiple=Decimal("1")).rate == "0"
    between = one("EAR", "ear_earthquake_excess_discount", earthquake_excess_multiple=Decimal("3"))
    assert between.status == "NEEDS_REVIEW"
    assert one("EAR", "ear_earthquake_excess_discount").status == "NOT_APPLICABLE"
    large = one("EAR", "ear_earthquake_excess_discount", earthquake_excess_multiple=Decimal("2"), sum_insured=money(200 * CRORE))
    assert large.status == "NOT_APPLICABLE"
    assert one("EAR", "ear_earthquake_excess_discount", earthquake_excess_multiple=Decimal("0")).status == "INVALID_INPUT"


def test_the_car_earthquake_discount_clause_speaks_of_zones_one_and_two_only():
    zone_one = one("CAR", "car_earthquake_excess_discount", earthquake_excess_multiple=Decimal("2"), earthquake_zone="I")
    assert zone_one.status == "SUCCESS" and Decimal(zone_one.rate) == Decimal("5")
    zone_three = one("CAR", "car_earthquake_excess_discount", earthquake_excess_multiple=Decimal("2"), earthquake_zone="III")
    assert zone_three.status == "NEEDS_REVIEW"
    assert "Zones I and II" in zone_three.review_reasons[0]
    # The EAR clause has no such limit.
    assert one("EAR", "ear_earthquake_excess_discount", earthquake_excess_multiple=Decimal("2"), earthquake_zone="III").status == "SUCCESS"


def test_earthquake_cover_left_out_in_zones_one_and_two_charges_nothing():
    base = dict(sum_insured=money("20000000"), earthquake_occupancy="INDUSTRIAL", duration_count=12, duration_unit="month")
    left_out = one("EAR", "ear_earthquake_additional_premium", earthquake_zone="II", earthquake_cover=False, **base)
    assert left_out.status == "NOT_APPLICABLE"
    assert "premium" not in left_out.as_dict()
    assert "optional in Zones I and II" in left_out.warnings[0]
    # In Zone IV the tariff does not make the cover optional, so it is rated as before, with a warning.
    zone_four = one("EAR", "ear_earthquake_additional_premium", earthquake_zone="IV", earthquake_cover=False, **base)
    assert zone_four.status == "SUCCESS"
    # 2,00,00,000 × 0.05 / 1000.
    assert Decimal(zone_four.premium) == Decimal("1000")
    assert any("optional only in Zones I and II" in line for line in zone_four.warnings)
    asked = one("EAR", "ear_earthquake_additional_premium", earthquake_zone="II", earthquake_cover=True, **base)
    # 2,00,00,000 × 0.25 / 1000.
    assert Decimal(asked.premium) == Decimal("5000")


def test_glass_breakage_loads_the_car_rate_by_a_quarter():
    base = dict(tariff_risk_code="014043", sum_insured=money("10000000"), duration_count=3, duration_unit="month")
    glass = one("CAR", "car_glass_breakage", glass_breakage=True, **base)
    assert glass.status == "SUCCESS"
    # Basic rate 2.00 per mille; 25% of it is 0.50. 1,00,00,000 × 0.50 / 1000 = 5,000.
    assert Decimal(glass.rate) == Decimal("0.5")
    assert Decimal(glass.premium) == Decimal("5000")
    assert glass.excess == "10% of the aggregate sum insured of all glass items"
    assert one("CAR", "car_glass_breakage", glass_breakage=False, **base).status == "NOT_APPLICABLE"
    assert one("CAR", "car_glass_breakage", **base).status == "NOT_APPLICABLE"
    large = one("CAR", "car_glass_breakage", glass_breakage=True, **{**base, "sum_insured": money(200 * CRORE)})
    assert large.status == "NEEDS_REVIEW"
    no_rate = one("CAR", "car_glass_breakage", glass_breakage=True, sum_insured=money("10000000"))
    assert no_rate.status == "MISSING_INPUT" and "basic_rate" in no_rate.missing_inputs


def test_cross_liability_is_half_the_third_party_premium():
    base = dict(
        tariff_risk_code="010102",
        sum_insured=money("20000000"),
        duration_count=12,
        duration_unit="month",
        testing_count=1,
        testing_unit="month",
        requested_tpl=money("5000000"),
    )
    cross = one("EAR", "ear_cross_liability", cross_liability=True, **base)
    assert cross.status == "SUCCESS"
    # Basic rate 2.25 + 0.05 × 10 = 2.75. Third party 50,00,000 × 2.75 / 1000 = 13,750. Half is 6,875.
    assert Decimal(cross.premium) == Decimal("6875")
    assert cross.inputs["ear_tpl_limit_premium"] == "13750.000"
    assert one("EAR", "ear_cross_liability", **base).status == "NOT_APPLICABLE"
    without_tpl = one("EAR", "ear_cross_liability", cross_liability=True, **{**base, "requested_tpl": None})
    assert without_tpl.status == "MISSING_INPUT"
    assert "premium" not in without_tpl.as_dict()
    # A CAR case has no such rule.
    assert one("CAR", "ear_cross_liability", cross_liability=True).status == "RULE_NOT_FOUND"


def test_express_freight_is_charged_at_the_basic_rate_on_the_limit():
    freight = one(
        "CAR",
        "car_express_freight",
        tariff_risk_code="014043",
        sum_insured=money("10000000"),
        duration_count=3,
        duration_unit="month",
        expediting_limit=money("1000000"),
    )
    # 10,00,000 × 2.00 / 1000.
    assert freight.status == "SUCCESS" and Decimal(freight.premium) == Decimal("2000")


def test_catalyst_during_hot_testing():
    large = one("EAR", "ear_catalyst_hot_testing", catalyst_value=money("30000000"))
    # 3,00,00,000 × 20 / 1000 = 6,00,000. Excess 5% of 3 crore = 15,00,000, above the minimum.
    assert Decimal(large.premium) == Decimal("600000")
    assert large.excess == "Rs 1500000, over and above the policy excess"
    small = one("EAR", "ear_catalyst_hot_testing", catalyst_value=money("2000000"))
    # 20,00,000 × 20 / 1000 = 40,000. 5% is 1,00,000, below the Rs 2,50,000 minimum.
    assert Decimal(small.premium) == Decimal("40000")
    assert small.excess == "Rs 250000, over and above the policy excess"
    assert one("EAR", "ear_catalyst_hot_testing").status == "NOT_APPLICABLE"
    assert one("EAR", "ear_catalyst_hot_testing", catalyst_value=money("0")).status == "INVALID_INPUT"


def test_excess_for_acts_of_god_perils():
    def car(code: str, zone: str, **extra):
        return one("CAR", "car_aog_excess", tariff_risk_code=code, earthquake_zone=zone, **extra)

    # Row 014043 prints Rs 20,000 in column 7.
    assert car("014043", "I").excess == "5% of the claim amount, minimum Rs 25000 per claim, for Acts of God perils and collapse"
    assert "minimum Rs 20000" in car("014043", "II").excess
    assert "minimum Rs 20000" in car("014043", "I", earthquake_cover=False).excess
    assert "minimum Rs 20000" in car("014043", "IV").excess
    # Row CAR-009 prints Rs 2,00,000, which is higher than the Zone I figure.
    assert "minimum Rs 200000" in car("CAR-009", "I").excess
    assert one("CAR", "car_aog_excess", tariff_risk_code="014043").status == "MISSING_INPUT"
    ear = one("EAR", "ear_aog_excess", tariff_risk_code="010102")
    assert ear.excess == "10% of the claim amount, minimum Rs 30000, upper limit Rs 50000000"
    flat = one("EAR", "ear_aog_excess", tariff_risk_code="032201")
    assert flat.status == "NEEDS_REVIEW"
    assert "FLAT" in flat.review_reasons[0]


def test_three_more_annex_tiers_follow_the_limits_printed():
    rows = {row["letter"]: row for row in _annex()["EAR"]["rows"]}
    assert rows["a)"]["group_codes"] == ["A", "B", "C", "D"]
    assert "with FLEXA" in rows["a)"]["limits"] and "without FLEXA" in rows["a)"]["limits"]
    assert sorted(SURROUNDING_TIERS.values()) == ["A", "B", "C", "D"]

    def surrounding(limit, flexa):
        return resolve_tier(
            "a)", EvaluationInputs(sum_insured=money(100 * CRORE), surrounding_limit=money(limit), surrounding_flexa=flexa)
        )[0]

    assert surrounding(10 * CRORE, False) == "A"
    assert surrounding(10 * CRORE, True) == "B"
    assert surrounding(10 * CRORE + 1, False) == "C"
    assert surrounding(10 * CRORE + 1, True) == "D"
    assert surrounding(10 * CRORE, None) is None
    assert resolve_tier("d)", EvaluationInputs(reinstatement_percent=Decimal("10")))[0] == "O"
    assert resolve_tier("d)", EvaluationInputs(reinstatement_percent=Decimal("50")))[0] == "A"
    assert resolve_tier("d)", EvaluationInputs(reinstatement_percent=Decimal("100")))[0] == "B"
    assert resolve_tier("d)", EvaluationInputs(reinstatement_percent=Decimal("120")))[0] is None
    assert resolve_tier("m)", EvaluationInputs(expediting_claim_percent=Decimal("30")))[0] == "O"
    assert resolve_tier("m)", EvaluationInputs(expediting_claim_percent=Decimal("31")))[0] == "A"


def test_the_ear_form_answers_for_earthquake_cover_and_express_freight_are_read():
    from realistic import filled_form

    rows = filled_form(
        "EAR",
        {
            1: ["Eastbrook Gases Ltd"],
            2: ["Apex Erectors"],
            7: ["Air compressor station"],
            31: ["", "", "", "No"],
            68: ["", "Rs. 12,00,000", "", ""],
        },
    )
    table = tuple(tuple(Cell(text, f"r{r}c{c}", None) for c, text in enumerate(row)) for r, row in enumerate(rows))
    answers = {answer.field: answer.text for answer in read_form(table)}
    assert answers["earthquake_cover"] == "No"
    assert answers["expediting_limit"] == "Rs. 12,00,000"
    blank = filled_form("EAR", {})
    blank_table = tuple(tuple(Cell(text, f"r{r}c{c}", None) for c, text in enumerate(row)) for r, row in enumerate(blank))
    assert read_form(blank_table) == []


def test_summary_applies_the_earthquake_discount_and_lists_the_excesses(tmp_path):
    from test_underwriting import ear_case

    store, case_id = ear_case(tmp_path)
    store.set_manual(
        case_id,
        {
            "location_in_india": "YES",
            "project_months": "12",
            "earthquake_zone": "II",
            "earthquake_excess_multiple": "5",
            "cross_liability": "YES",
            "catalyst_value": "2000000",
        },
    )
    summary = store.run_underwriting(case_id)
    lines = {line.rule_id: line for line in summary.premium.lines}
    earthquake = lines["ear_earthquake_additional_premium"]
    # Zone II industrial: 2,00,00,000 × 0.25 / 1000 = 5,000, less 10% for five times the earthquake excess.
    assert earthquake.premium == "5000"
    assert earthquake.after_discount == "4500"
    assert summary.premium.earthquake_discount_percent == "10"
    # Third party 50,00,000 × 3.35 / 1000 = 16,750; cross liability is half of it.
    assert lines["ear_cross_liability"].premium == "8375"
    assert lines["ear_catalyst_hot_testing"].premium == "40000"
    assert "car_glass_breakage" not in lines
    excesses = {rule_id: excess for _label, excess, rule_id in summary.premium.excesses}
    assert excesses["ear_aog_excess"].startswith("10% of the claim amount, minimum Rs 30000")
    assert "normal minimum 10000" in excesses["ear_basic_rate_schedule"]
    assert "ear_catalyst_hot_testing" in excesses
