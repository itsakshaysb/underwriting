from decimal import Decimal

from underwriting.tariff_engine.basic_rate import car_basic_rate, ear_basic_rate, whole_months
from underwriting.tariff_engine.decimals import CRORE, D, PER_MILLE, ROUNDING, text
from underwriting.tariff_engine.discount_calculator import (
    apply_floor,
    apply_loading,
    apply_percent,
    claims_band,
    large_project_net_rate,
    step_discount,
    volume_discount,
)
from underwriting.tariff_engine.eligibility import civil_works_share
from underwriting.tariff_engine.excess_calculator import flat_excess, percent_of_amount, percent_with_minimum
from underwriting.tariff_engine.models import EvaluationInputs, Rule, RuleOutcome, VerificationStatus
from underwriting.tariff_engine.rate_calculator import earthquake_premium, escalation_chargeable_base
from underwriting.tariff_engine.schedule import find_item, load_schedule
from underwriting.tariff_engine.source_resolver import resolve_source


def evaluate_rule(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    blocked = [name for name in rule.required_inputs if name in inputs.blocked]
    if blocked and rule.verification_status is VerificationStatus.VERIFIED:
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            review_reasons=tuple(
                f"{name} is {inputs.blocked[name]} and was not used" for name in blocked
            ),
        )
    if rule.verification_status is not VerificationStatus.VERIFIED:
        return _recorded(rule, inputs)
    if rule.calculation_method == "per_mille_per_annum_on_sum_insured":
        return _earthquake(rule, inputs)
    if rule.calculation_method == "escalation_chargeable_base":
        return _escalation(rule, inputs)
    if rule.calculation_method == "flat_excess":
        return _flat_excess(rule, inputs)
    if rule.calculation_method == "percent_of_claim_with_minimum":
        return _claim_excess(rule, inputs)
    if rule.calculation_method == "percent_premium_and_excess":
        return _percent_pair(rule, inputs)
    if rule.calculation_method == "higher_excess_discount":
        return _higher_excess(rule, inputs)
    if rule.calculation_method == "large_project_net_rate":
        return _large_project(rule, inputs)
    if rule.calculation_method == "claims_experience_adjustment":
        return _claims(rule, inputs)
    if rule.calculation_method == "tpl_limit":
        return _tpl(rule, inputs)
    if rule.calculation_method == "cpm_attachment_threshold":
        return _cpm(rule, inputs)
    if rule.calculation_method == "fire_protection_excess":
        return _fire_excess(rule, inputs)
    if rule.calculation_method == "civil_works_eligibility":
        return _civil(rule, inputs)
    if rule.calculation_method == "jurisdiction_india":
        return _india(rule, inputs)
    if rule.calculation_method == "schedule_basic_rate":
        return _schedule_rate(rule, inputs)
    if rule.calculation_method == "rate_on_limit":
        return _rate_on_limit(rule, inputs)
    if rule.calculation_method == "earthquake_excess_discount":
        return _earthquake_excess_discount(rule, inputs)
    if rule.calculation_method == "loading_on_basic_premium":
        return _loading_on_basic(rule, inputs)
    if rule.calculation_method == "share_of_rule_premium":
        return evaluate_share(rule, inputs, None)
    if rule.calculation_method == "per_mille_on_value":
        return _per_mille_on_value(rule, inputs)
    if rule.calculation_method == "aog_excess":
        return _aog_excess(rule, inputs)
    return _recorded(rule, inputs)


def _base(rule: Rule, status: str, formula: str, inputs: dict | None = None, **kwargs) -> RuleOutcome:
    return RuleOutcome(
        rule_id=rule.rule_id,
        policy_type=rule.policy_type,
        topic=rule.topic,
        status=status,
        verification_status=rule.verification_status.value,
        inputs=inputs or {},
        formula=formula,
        source=resolve_source(rule),
        conditions=rule.conditions,
        **kwargs,
    )


def _recorded(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    status = rule.verification_status.value
    reason = rule.review_reason or "this provision is not calculated"
    blocked = _blocked(rule, inputs)
    return _base(
        rule,
        status,
        "not calculated",
        inputs=_shown(inputs, rule.required_inputs),
        review_reasons=(reason,),
        missing_inputs=tuple(blocked),
        warnings=tuple(rule.exceptions),
    )


_OPTIONAL_ZONES = ("I", "II")


def _earthquake(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    rates = rule.rate_or_factor or {}
    zone = (inputs.earthquake_zone or "").strip().upper()
    if inputs.earthquake_cover is False and zone in _OPTIONAL_ZONES:
        return _base(
            rule,
            "NOT_APPLICABLE",
            "earthquake cover is not asked for",
            inputs={"earthquake_cover": "NO", "earthquake_zone": zone},
            warnings=(
                f"the tariff makes earthquake cover optional in Zones I and II (section 9); it was not asked for, so no earthquake premium is charged for this Zone {zone} risk",
            ),
        )
    found = earthquake_premium(
        inputs.earthquake_zone,
        inputs.sum_insured,
        inputs.duration_count,
        inputs.duration_unit,
        rates["zones"],
        int(rates["full_period_months"]),
        occupancy=inputs.earthquake_occupancy,
        over_period_reason=rates["over_period_reason"],
        beyond_full_period=rates.get("beyond_full_period", "REVIEW"),
    )
    outcome = _from_calc(rule, found, premium=True)
    if found["status"] == "SUCCESS":
        outcome.warnings = tuple(rule.exceptions) + tuple(found.get("notes", ())) + outcome.warnings
        if inputs.earthquake_cover is False:
            outcome.warnings += (
                f"earthquake cover was marked as not asked for, and the tariff makes it optional only in Zones I and II; this Zone {zone} risk is rated as before",
            )
    return outcome


def _escalation(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    rates = rule.rate_or_factor or {}
    found = escalation_chargeable_base(
        inputs.sum_insured,
        inputs.escalation_percent,
        inputs.escalation_amount,
        amount_allowed=bool(rates.get("amount_allowed")),
        cap_percent=D(rates["cap_percent"]),
        charge_percent=D(rates["charge_percent"]),
    )
    outcome = _from_calc(rule, found, chargeable=True)
    if found["status"] == "SUCCESS":
        outcome.premium = None
        priced = _at_basic_rate(inputs, found["chargeable_base"], outcome)
        if not priced:
            outcome.warnings = tuple(found["warnings"]) + outcome.warnings
    return outcome


def _flat_excess(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    rates = rule.rate_or_factor or {}
    found = flat_excess(D(rates["amount"]), rates["currency"])
    return _from_calc(rule, found, excess=True)


def _claim_excess(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    if inputs.claim_during_testing is True:
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            review_reasons=(
                "the storage clause names a testing-period excess that is not a complete formula in the extracted text",
            ),
        )
    rates = rule.rate_or_factor or {}
    found = percent_with_minimum(
        inputs.claim_amount,
        D(rates["percent"]),
        D(rates["minimum_amount"]),
        rates["currency"],
    )
    return _from_calc(rule, found, excess=True)


def _percent_pair(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    selected = inputs.air_freight_selected if rule.topic == "air_freight" else inputs.customs_selected
    amount = inputs.indemnity_amount if rule.topic == "air_freight" else inputs.customs_amount
    incurred = inputs.incurred_amount if rule.topic == "air_freight" else inputs.customs_incurred
    if selected is False:
        return _base(rule, "NOT_APPLICABLE", "cover was not requested", inputs={"selected": False})
    rates = rule.rate_or_factor or {}
    if rates.get("amount_only") and amount is None and selected is not True:
        return _base(
            rule,
            "MISSING_INPUT",
            "not calculated",
            missing_inputs=("selected_amount",),
        )
    premium = percent_of_amount(amount, D(rates["premium_percent"]), "selected_amount")
    excess = percent_of_amount(incurred, D(rates["excess_percent"]), "incurred_amount")
    if premium["status"] == "SUCCESS" and excess["status"] == "SUCCESS" and premium["currency"] != excess["currency"]:
        return _base(
            rule,
            "NEEDS_REVIEW",
            str(rates["formula"]),
            review_reasons=("the selected amount and the incurred amount use different currencies, and the tariff states no exchange rate",),
        )
    if premium["status"] != "SUCCESS" or excess["status"] != "SUCCESS":
        missing = tuple(premium.get("missing", ())) + tuple(excess.get("missing", ()))
        status = premium["status"] if premium["status"] != "SUCCESS" else excess["status"]
        reason = premium.get("reason") or excess.get("reason")
        return _base(
            rule,
            status,
            rates["formula"],
            inputs={"premium_percent": rates["premium_percent"], "excess_percent": rates["excess_percent"]},
            missing_inputs=missing,
            review_reasons=(reason,) if reason and status == "NEEDS_REVIEW" else (),
        )
    return _base(
        rule,
        "SUCCESS",
        str(rates["formula"]),
        inputs={**premium["inputs"], "incurred_amount": excess["inputs"]["incurred_amount"]},
        premium=text(premium["amount"]),
        excess=text(excess["amount"]),
        currency=premium["currency"],
        rate=str(rates["premium_percent"]),
        rate_unit="percent",
        rounding=premium["rounding"],
        warnings=(
            "the policy excess that the tariff adds to this percentage is not calculated, because that excess is not a single verified amount",
        ),
    )


def _higher_excess(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    if inputs.sum_insured is None:
        return _base(rule, "MISSING_INPUT", "not calculated", missing_inputs=("sum_insured",))
    if inputs.sum_insured.amount <= 0:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=("sum insured must be greater than zero",))
    if inputs.sum_insured.currency != "INR":
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            review_reasons=("the Rs 100 crore threshold is stated in rupees and no exchange rate is given",),
        )
    if inputs.sum_insured.amount > D((rule.limits or {})["maximum_sum_insured_inr"]):
        return _base(
            rule,
            "NOT_APPLICABLE",
            "not calculated",
            inputs={"sum_insured": text(inputs.sum_insured.amount)},
            review_reasons=(
                "sum insured is above Rs 100 crore, so the large-project annex states the order of discounts instead of this scale alone",
            ),
        )
    if inputs.normal_excess_multiple is None or inputs.companion_excess_multiple is None:
        return _base(
            rule,
            "MISSING_INPUT",
            "not calculated",
            missing_inputs=("normal_excess_multiple", "companion_excess_multiple"),
        )
    if inputs.normal_excess_multiple <= 0 or inputs.companion_excess_multiple <= 0:
        return _base(
            rule,
            "INVALID_INPUT",
            "not calculated",
            review_reasons=("an excess multiple must be greater than zero",),
        )
    if inputs.normal_excess_multiple != inputs.companion_excess_multiple:
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            inputs={
                "normal_excess_multiple": text(inputs.normal_excess_multiple),
                "companion_excess_multiple": text(inputs.companion_excess_multiple),
            },
            review_reasons=(
                "the tariff requires both excesses to be increased at the same time and does not say which discount applies when the multiples differ",
            ),
        )
    steps = (rule.discounts_or_loadings or {})["steps"]
    percent = _excess_discount(inputs.normal_excess_multiple, steps)
    if percent is None:
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            inputs={"excess_multiple": text(inputs.normal_excess_multiple)},
            review_reasons=("the multiple is not one of the stated steps, and the tariff does not allow interpolation",),
        )
    shown = {
        "excess_multiple": text(inputs.normal_excess_multiple),
        "discount_percent": text(percent),
        "sum_insured": text(inputs.sum_insured.amount),
    }
    if inputs.subject_premium is None:
        return _base(
            rule,
            "SUCCESS",
            "discount_percent from the stated multiple; rupee discount needs a subject premium",
            inputs=shown,
            rate=text(percent),
            rate_unit="percent_discount",
        )
    if inputs.subject_premium.amount < 0:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=("subject premium cannot be negative",))
    discount = inputs.subject_premium.amount * percent / Decimal(100)
    return _base(
        rule,
        "SUCCESS",
        "discount_amount = subject_premium × discount_percent / 100",
        inputs={**shown, "subject_premium": text(inputs.subject_premium.amount), "currency": inputs.subject_premium.currency},
        rate=text(percent),
        rate_unit="percent_discount",
        rounding="exact decimal result; the tariff states no rounding method, so the result is not rounded",
        intermediates={"discount_amount": text(discount)},
    )


def _large_project(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    if inputs.sum_insured is None or inputs.basic_rate_per_mille is None or inputs.voluntary_excess_multiple is None:
        missing = []
        if inputs.sum_insured is None:
            missing.append("sum_insured")
        if inputs.basic_rate_per_mille is None:
            missing.append("basic_rate_per_mille")
        if inputs.voluntary_excess_multiple is None:
            missing.append("voluntary_excess_multiple")
        return _base(rule, "MISSING_INPUT", "not calculated", missing_inputs=tuple(missing))
    if inputs.sum_insured.currency != "INR":
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            review_reasons=("the crore bands are stated in rupees and no exchange rate is given",),
        )
    if inputs.sum_insured.amount <= 0 or inputs.basic_rate_per_mille <= 0:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=("sum insured and basic rate must be greater than zero",))
    if inputs.sum_insured.amount <= 100 * CRORE:
        return _base(
            rule,
            "NOT_APPLICABLE",
            "not calculated",
            inputs={"sum_insured": text(inputs.sum_insured.amount)},
            review_reasons=("the annex applies above Rs 100 crore; at or below that figure no volume discount is granted",),
        )
    band = volume_discount(inputs.sum_insured.amount, (rule.discounts_or_loadings or {})["volume_bands"])
    if band["status"] != "SUCCESS":
        return _base(rule, "NEEDS_REVIEW", "not calculated", review_reasons=(band["reason"],), inputs={"crores": band["crores"]})
    if inputs.voluntary_excess_multiple <= 0:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=("an excess multiple must be greater than zero",))
    voluntary = _excess_discount(inputs.voluntary_excess_multiple, (rule.discounts_or_loadings or {})["voluntary_steps"])
    if voluntary is None:
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            inputs={"voluntary_excess_multiple": text(inputs.voluntary_excess_multiple)},
            review_reasons=("the voluntary-excess multiple is not one of the stated steps, and the tariff does not allow interpolation",),
        )
    net = large_project_net_rate(
        inputs.basic_rate_per_mille,
        band["discount_percent"],
        voluntary,
        D((rule.discounts_or_loadings or {})["floor_percent_of_basic"]),
    )
    return _base(
        rule,
        "SUCCESS",
        net["formula"],
        inputs={
            "sum_insured": text(inputs.sum_insured.amount),
            "basic_rate_per_mille": text(inputs.basic_rate_per_mille),
            "volume_discount_percent": text(band["discount_percent"]),
            "voluntary_discount_percent": text(voluntary),
        },
        rate=text(net["net_rate"]),
        rate_unit="per_mille",
        premium=text(inputs.sum_insured.amount * net["net_rate"] / PER_MILLE),
        currency="INR",
        rounding=ROUNDING,
        intermediates={
            "after_volume": text(net["after_volume"]),
            "after_voluntary": text(net["after_voluntary"]),
            "floor": text(net["floor"]),
            "floor_applied": net["floored"],
        },
        warnings=(
            _basic_rate_note(inputs),
            "the premium is the net rate on the sum insured; the annex's extra rates for additional covers are not included in it",
        ),
    )


def _claims(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    missing = []
    if inputs.sum_insured is None:
        missing.append("sum_insured")
    if inputs.claims_ratio_percent is None:
        missing.append("claims_ratio_percent")
    if inputs.extension_rate_per_mille is None:
        missing.append("extension_rate_per_mille")
    if inputs.basic_rate_per_mille is None:
        missing.append("basic_rate_per_mille")
    if missing:
        return _base(rule, "MISSING_INPUT", "not calculated", missing_inputs=tuple(missing))
    assert inputs.sum_insured is not None
    if inputs.sum_insured.currency != "INR":
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            review_reasons=("the Rs 100 crore threshold is stated in rupees and no exchange rate is given",),
        )
    if inputs.sum_insured.amount <= 0:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=("sum insured must be greater than zero",))
    if inputs.sum_insured.amount <= 100 * CRORE:
        return _base(
            rule,
            "INELIGIBLE",
            "not calculated",
            inputs={"sum_insured": text(inputs.sum_insured.amount)},
            review_reasons=("extensions with sum insured at or below Rs 100 crore are not eligible for this discount or loading",),
        )
    if inputs.claims_ratio_percent < 0 or inputs.extension_rate_per_mille < 0 or inputs.basic_rate_per_mille <= 0:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=("rates cannot be negative and the basic rate must be greater than zero",))
    adjustment = claims_band(inputs.claims_ratio_percent, (rule.discounts_or_loadings or {})["bands"])
    if adjustment is None:
        return _base(rule, "NEEDS_REVIEW", "not calculated", review_reasons=("the claims ratio is outside the stated bands",))
    if adjustment < 0:
        adjusted = apply_percent(inputs.extension_rate_per_mille, -adjustment)
    elif adjustment > 0:
        adjusted = apply_loading(inputs.extension_rate_per_mille, adjustment)
    else:
        adjusted = inputs.extension_rate_per_mille
    net, floor, floored = apply_floor(
        adjusted,
        inputs.basic_rate_per_mille,
        D((rule.discounts_or_loadings or {})["floor_percent_of_basic"]),
    )
    return _base(
        rule,
        "SUCCESS",
        "adjusted extension rate from the claims-ratio band, not below 40% of the basic CAR rate",
        inputs={
            "claims_ratio_percent": text(inputs.claims_ratio_percent),
            "extension_rate_per_mille": text(inputs.extension_rate_per_mille),
            "basic_rate_per_mille": text(inputs.basic_rate_per_mille),
            "adjustment_percent": text(adjustment),
        },
        rate=text(net),
        rate_unit="per_mille",
        intermediates={
            "before_floor": text(adjusted),
            "floor": text(floor),
            "floor_applied": floored,
        },
    )


def _tpl(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    if inputs.sum_insured is None:
        return _base(rule, "MISSING_INPUT", "not calculated", missing_inputs=("sum_insured",))
    if inputs.sum_insured.amount <= 0:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=("sum insured must be greater than zero",))
    if inputs.sum_insured.currency != "INR":
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            review_reasons=("the Rs 10 crore threshold is stated in rupees and no exchange rate is given",),
        )
    limits = rule.limits or {}
    threshold = D(limits["sum_insured_threshold_inr"])
    if inputs.sum_insured.amount <= threshold:
        limit = D(limits["limit_upto_threshold_inr"])
        formula = "sum insured up to Rs 10 crore: tariff third-party limit up to Rs 1 crore"
        intermediates = {"band": "upto_10_crore"}
    else:
        if inputs.erected_value is None:
            return _base(
                rule,
                "MISSING_INPUT",
                "not calculated",
                missing_inputs=("erected_value",),
                review_reasons=("the tariff uses the completely erected value, which is not taken from the sum insured or the contract value",),
            )
        if inputs.erected_value.currency != "INR" or inputs.erected_value.amount < 0:
            return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=("erected value must be a non-negative INR amount",))
        share = inputs.erected_value.amount * D(limits["share_of_erected_value"])
        cap = D(limits["absolute_cap_inr"])
        limit = share if share < cap else cap
        formula = "min(10% × completely erected value, Rs 10 crore)"
        intermediates = {"ten_percent_of_erected_value": text(share), "absolute_cap": text(cap)}
    reasons: tuple[str, ...] = ()
    status = "SUCCESS"
    if inputs.requested_tpl is not None:
        if inputs.requested_tpl.currency != "INR":
            return _base(
                rule,
                "NEEDS_REVIEW",
                formula,
                review_reasons=("the requested third-party amount is not in INR and no exchange rate is given",),
            )
        if inputs.requested_tpl.amount > limit:
            status = "NEEDS_REVIEW"
            reasons = (
                "the requested third-party limit is above the tariff limit; the tariff says the excess is outside this tariff",
            )
    outcome = _base(
        rule,
        status,
        formula,
        inputs={
            "sum_insured": text(inputs.sum_insured.amount),
            "tariff_limit": text(limit),
        },
        limit=text(limit),
        currency="INR",
        intermediates=intermediates,
        review_reasons=reasons,
    )
    if status != "SUCCESS" or inputs.requested_tpl is None:
        outcome.warnings = ("no third-party premium is calculated without a requested limit within the tariff limit",)
        return outcome
    if not _at_basic_rate(inputs, inputs.requested_tpl.amount, outcome):
        outcome.warnings = ("no third-party premium is calculated because no basic rate was determined for this case",)
    return outcome


def _cpm(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    if inputs.cpm_selected is False:
        return _base(rule, "NOT_APPLICABLE", "CPM equipment was not requested", inputs={"cpm_selected": False})
    if inputs.sum_insured is None or inputs.cpm_sum_insured is None:
        missing = []
        if inputs.sum_insured is None:
            missing.append("sum_insured")
        if inputs.cpm_sum_insured is None:
            missing.append("cpm_sum_insured")
        return _base(rule, "MISSING_INPUT", "not calculated", missing_inputs=tuple(missing))
    if inputs.sum_insured.currency != "INR" or inputs.cpm_sum_insured.currency != "INR":
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            review_reasons=("the 5% and Rs 25 lakh threshold is stated in rupees and no exchange rate is given",),
        )
    if inputs.sum_insured.amount <= 0 or inputs.cpm_sum_insured.amount <= 0:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=("sum insured and CPM sum insured must be greater than zero",))
    rates = rule.rate_or_factor or {}
    five_percent = inputs.sum_insured.amount * D(rates["percent_of_sum_insured"])
    cap = D(rates["cap_inr"])
    threshold = five_percent if five_percent < cap else cap
    shown = {
        "sum_insured": text(inputs.sum_insured.amount),
        "cpm_sum_insured": text(inputs.cpm_sum_insured.amount),
        "five_percent_of_sum_insured": text(five_percent),
        "cap": text(cap),
        "threshold": text(threshold),
    }
    if inputs.cpm_sum_insured.amount > threshold:
        return _base(
            rule,
            "INELIGIBLE",
            "CPM sum insured exceeds the lower of 5% of the project sum insured and Rs 25 lakh",
            inputs=shown,
            limit=text(threshold),
            currency="INR",
            review_reasons=("the clause says this CPM sum insured should be covered under a Contractor's Plant and Machinery policy",),
            warnings=("no CAR or EAR premium is calculated for that separate CPM policy",),
        )
    return _base(
        rule,
        "SUCCESS",
        "threshold = min(5% × project sum insured, Rs 25 lakh); CPM sum insured does not exceed it",
        inputs=shown,
        limit=text(threshold),
        currency="INR",
        warnings=("the rate, terms and excesses are those of the Contractor's Plant and Machinery tariff, which is not this document, so no premium is calculated",),
    )


def _fire_excess(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    if inputs.site_unprotected is not True:
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            review_reasons=(
                "the stated fire excess applies to unprotected sites, and a yes/no fire-protection flag does not establish that the site is unprotected or that Rule 11A was met",
            ),
        )
    if inputs.sum_insured is None or inputs.claim_amount is None or inputs.testing_excess is None:
        missing = []
        if inputs.sum_insured is None:
            missing.append("sum_insured")
        if inputs.claim_amount is None:
            missing.append("claim_amount")
        if inputs.testing_excess is None:
            missing.append("testing_excess")
        return _base(rule, "MISSING_INPUT", "not calculated", missing_inputs=tuple(missing))
    moneys = (inputs.sum_insured, inputs.claim_amount, inputs.testing_excess)
    if any(item.currency != "INR" for item in moneys):
        return _base(rule, "NEEDS_REVIEW", "not calculated", review_reasons=("the fire-protection excess is stated in rupees and no exchange rate is given",))
    if inputs.sum_insured.amount <= 0 or inputs.claim_amount.amount <= 0 or inputs.testing_excess.amount < 0:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=("sum insured and claim amount must be greater than zero",))
    rates = rule.rate_or_factor or {}
    band = rates["at_or_above"] if inputs.sum_insured.amount >= D(rates["threshold_inr"]) else rates["below"]
    percent = D(band["percent"])
    cap = D(band["cap_inr"])
    if inputs.testing_excess.amount > cap:
        return _base(
            rule,
            "NEEDS_REVIEW",
            "max(percent of claim, testing-period excess), then not above the stated cap",
            inputs={"testing_excess": text(inputs.testing_excess.amount), "cap": text(cap)},
            review_reasons=("the testing-period excess is above the stated upper limit, and the clause does not say which bound prevails",),
        )
    raw = inputs.claim_amount.amount * percent / Decimal(100)
    floored = raw if raw >= inputs.testing_excess.amount else inputs.testing_excess.amount
    excess = floored if floored <= cap else cap
    return _base(
        rule,
        "SUCCESS",
        "excess = min(max(percent × claim, testing-period excess), upper limit)",
        inputs={
            "sum_insured": text(inputs.sum_insured.amount),
            "claim_amount": text(inputs.claim_amount.amount),
            "testing_excess": text(inputs.testing_excess.amount),
            "percent": text(percent),
            "upper_limit": text(cap),
        },
        excess=text(excess),
        currency="INR",
        rate=text(percent),
        rate_unit="percent_of_claim",
        rounding="exact decimal result; the tariff states no rounding method, so the result is not rounded",
        intermediates={"percent_of_claim": text(raw), "after_minimum": text(floored)},
        warnings=("the permissive 2.5% premium discount for Rule 11A compliance is not applied",),
    )


def _civil(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    if inputs.location_in_india is False:
        return _base(
            rule,
            "INELIGIBLE",
            "the CAR tariff applies to risks located in India whose civil works are more than half of the contract value",
            inputs={"location_in_india": False},
            review_reasons=("the risk is not located in India",),
        )
    share = civil_works_share(inputs.civil_works_value, inputs.contract_value)
    if share["status"] == "INVALID_INPUT":
        return _base(rule, "INVALID_INPUT", share["formula"] if "formula" in share else "not calculated", review_reasons=(share["reason"],))
    if share["status"] == "SUCCESS" and not share["more_than_half"]:
        return _base(
            rule,
            "INELIGIBLE",
            share["formula"],
            inputs=share["inputs"],
            intermediates=share["intermediates"],
            review_reasons=("civil works are not more than 50% of the total contract value, so this CAR tariff does not apply",),
        )
    if inputs.location_in_india is None:
        missing = tuple(share.get("missing", ()))
        return _base(
            rule,
            "NEEDS_REVIEW",
            "civil works share and location in India are both required",
            inputs=share.get("inputs", {}),
            intermediates=share.get("intermediates"),
            missing_inputs=missing,
            review_reasons=("the tariff applies to risks located in India, and the submission does not establish that",),
        )
    if share["status"] != "SUCCESS":
        return _base(rule, share["status"], "not calculated", missing_inputs=tuple(share.get("missing", ())))
    return _base(
        rule,
        "SUCCESS",
        share["formula"],
        inputs={**share["inputs"], "location_in_india": True},
        intermediates=share["intermediates"],
    )


def _india(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    if inputs.location_in_india is True:
        return _base(rule, "SUCCESS", "risk located in India", inputs={"location_in_india": True})
    if inputs.location_in_india is False:
        return _base(
            rule,
            "INELIGIBLE",
            "this tariff applies to risks located in India",
            inputs={"location_in_india": False},
            review_reasons=("the risk is not located in India",),
        )
    return _base(
        rule,
        "NEEDS_REVIEW",
        "not calculated",
        review_reasons=("the tariff applies to risks located in India, and the submission does not establish that",),
    )


def _from_calc(rule: Rule, found: dict, *, premium: bool = False, excess: bool = False, chargeable: bool = False) -> RuleOutcome:
    status = found["status"]
    if status != "SUCCESS":
        return _base(
            rule,
            status,
            found.get("formula", "not calculated"),
            inputs=found.get("inputs", {}),
            missing_inputs=tuple(found.get("missing", ())),
            review_reasons=(found["reason"],) if found.get("reason") else (),
        )
    return _base(
        rule,
        "SUCCESS",
        found["formula"],
        inputs=found["inputs"],
        premium=text(found["premium"]) if premium else None,
        excess=text(found["excess"]) if excess else None,
        chargeable_base=text(found["chargeable_base"]) if chargeable else None,
        currency=found.get("currency"),
        rate=text(found["rate"]) if "rate" in found else None,
        rate_unit=found.get("rate_unit"),
        rounding=found.get("rounding"),
        intermediates=found.get("intermediates"),
    )


def _blocked(rule: Rule, inputs: EvaluationInputs) -> list[str]:
    return [name for name in rule.required_inputs if name in inputs.blocked]


def _shown(inputs: EvaluationInputs, names: tuple[str, ...]) -> dict:
    shown = {}
    for name in names:
        if name in inputs.blocked:
            shown[name] = inputs.blocked[name]
    return shown


def ineligible_copy(rule: Rule, reason: str) -> RuleOutcome:
    return _base(
        rule,
        "INELIGIBLE",
        "not calculated",
        review_reasons=(reason,),
    )


_LARGE_PROJECT = 100 * CRORE


def _excess_discount(multiple: Decimal, steps: list[dict]) -> Decimal | None:
    """One times the minimum excess is the tariff excess itself, so it earns no discount."""
    if multiple == 1:
        return Decimal(0)
    return step_discount(multiple, steps)


def _basic_rate_note(inputs: EvaluationInputs) -> str:
    if inputs.basic_rate_origin == "schedule":
        return "the basic rate was computed from the rate schedule row selected for this case"
    return "the basic rate was entered by a person and was not read from the rate schedule"


def _at_basic_rate(inputs: EvaluationInputs, base: Decimal, outcome: RuleOutcome, factor: Decimal = Decimal(1)) -> bool:
    """Charge the case's basic rate on a base. Only for a rupee sum insured up to Rs 100 crore."""
    if inputs.basic_rate_per_mille is None or inputs.sum_insured is None:
        return False
    if inputs.sum_insured.currency != "INR" or inputs.sum_insured.amount > _LARGE_PROJECT:
        return False
    rate = inputs.basic_rate_per_mille * factor
    outcome.premium = text(base * rate / PER_MILLE)
    outcome.currency = "INR"
    outcome.rate = text(rate)
    outcome.rate_unit = "per_mille"
    outcome.rounding = ROUNDING
    outcome.formula = f"{outcome.formula}; premium = base × rate per mille / 1000"
    outcome.inputs = {**outcome.inputs, "basic_rate_per_mille": text(inputs.basic_rate_per_mille)}
    outcome.warnings = (_basic_rate_note(inputs),) + tuple(outcome.warnings)
    return True


def _testing_months(inputs: EvaluationInputs, days_per_month: int | None = None) -> dict:
    if inputs.testing_count is None or inputs.testing_unit is None:
        return {"status": "MISSING_INPUT", "missing": ["testing_period"]}
    if inputs.testing_unit.casefold().rstrip("s") == "day":
        if inputs.testing_count < 0:
            return {"status": "INVALID_INPUT", "reason": "testing_period cannot be negative"}
        if days_per_month:
            # A month or part thereof: every started block of days counts as one month.
            return {"status": "SUCCESS", "months": -(-inputs.testing_count // days_per_month)}
        if inputs.testing_count <= 28:
            return {"status": "SUCCESS", "months": 1 if inputs.testing_count else 0}
        return {
            "status": "NEEDS_REVIEW",
            "reason": "the testing period is given as more than 28 days; the schedule charges testing by the month or part thereof and the tariff gives no day count",
        }
    return whole_months(inputs.testing_count, inputs.testing_unit, "testing_period")


def _schedule_rate(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    ear = rule.policy_type == "EAR"
    missing = []
    if inputs.tariff_risk_code is None:
        missing.append("tariff_risk_code")
    if inputs.sum_insured is None:
        missing.append("sum_insured")
    if inputs.duration_count is None or inputs.duration_unit is None:
        missing.append("project_duration")
    if ear and (inputs.testing_count is None or inputs.testing_unit is None):
        missing.append("testing_period")
    if missing:
        return _base(rule, "MISSING_INPUT", "not calculated", missing_inputs=tuple(missing))
    assert inputs.tariff_risk_code is not None and inputs.sum_insured is not None
    item, problem = find_item(rule.policy_type, inputs.tariff_risk_code)
    if item is None:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=(problem or "schedule row not found",))
    schedule = load_schedule(rule.policy_type)
    source = {
        "document": schedule.source["document"],
        "page": item.page,
        "section": schedule.source["section"],
        "excerpt": " | ".join(item.printed),
        "pagination": schedule.source["pagination"],
    }
    if item.page is not None:
        source["page_source"] = f"knowledge/tariff/{rule.policy_type}/pages.json"
    shown: dict = {"schedule_row": item.label}

    def result(status: str, formula: str = "not calculated", **kwargs) -> RuleOutcome:
        outcome = _base(rule, status, formula, inputs=kwargs.pop("inputs", shown), **kwargs)
        outcome.source = source
        outcome.conditions = tuple(rule.conditions) + item.notes
        return outcome

    if item.status != "RATED" or item.rates is None:
        return result(
            "NEEDS_REVIEW",
            review_reasons=(f"the schedule prints no rate on this row: {item.instruction or item.description}",),
        )
    if inputs.sum_insured.amount <= 0:
        return result("INVALID_INPUT", review_reasons=("sum insured must be greater than zero",))
    if inputs.sum_insured.currency != "INR":
        return result(
            "NEEDS_REVIEW",
            review_reasons=("the schedule applies up to Rs 100 crore, stated in rupees, and no exchange rate is given",),
        )
    period = whole_months(inputs.duration_count, inputs.duration_unit, "project_duration")
    if period["status"] != "SUCCESS":
        return result(period["status"], review_reasons=(period["reason"],))
    months = period["months"]
    if months == 0:
        return result("INVALID_INPUT", review_reasons=("project duration must be greater than zero",))
    if ear:
        days = (rule.rate_or_factor or {}).get("testing_days_per_month")
        testing = _testing_months(inputs, int(days) if days else None)
        if testing["status"] != "SUCCESS":
            return result(testing["status"], review_reasons=(testing["reason"],))
        if testing["months"] > months:
            return result("INVALID_INPUT", review_reasons=("the testing period is longer than the policy period",))
        if testing["months"] > 12:
            return result(
                "NEEDS_REVIEW",
                review_reasons=("the tariff says the testing period shall in no case exceed 12 months",),
            )
        calc = ear_basic_rate(item, months, testing["months"])
    else:
        calc = car_basic_rate(item, months)
    rate = calc["rate"]
    shown = {
        "schedule_row": item.label,
        "sum_insured": text(inputs.sum_insured.amount),
        **calc["intermediates"],
    }
    warnings = list(item.warnings)
    premium = None
    formula = f"rate per mille = {calc['formula']}"
    if inputs.sum_insured.amount <= _LARGE_PROJECT:
        premium = text(inputs.sum_insured.amount * rate / PER_MILLE)
        formula = f"{formula}; premium = sum insured × rate per mille / 1000"
    else:
        warnings.append(
            "sum insured is above Rs 100 crore, so no premium is taken from this basic rate alone; the large-project net rate applies"
        )
    outcome = result(
        "SUCCESS",
        formula,
        inputs=shown,
        rate=text(rate),
        rate_unit="per_mille",
        premium=premium,
        currency="INR" if premium is not None else None,
        rounding=ROUNDING,
        intermediates=calc["intermediates"],
        warnings=tuple(warnings),
    )
    outcome.excess = _schedule_excess(item)
    return outcome


def _schedule_excess(item) -> str:
    excess = item.excess or {}
    if "as_printed" in excess:
        return f"as printed in the schedule: {excess['as_printed']}"
    names = [name for name in excess if name != "currency"]
    shown = {"aog_major_perils_collapse": "Acts of God, major perils and collapse"}
    parts = ", ".join(f"{shown.get(name, name.replace('_', ' '))} minimum {excess[name]}" for name in names)
    return f"5% of the claim amount, {parts}"


def _rate_on_limit(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    rates = rule.rate_or_factor or {}
    limit = getattr(inputs, rates["limit_input"])
    name = rates["limit_name"]
    factor = D(rates["factor_of_basic_rate"])
    if limit is None:
        return _base(rule, "MISSING_INPUT", "not calculated", missing_inputs=(name,))
    missing = []
    if inputs.sum_insured is None:
        missing.append("sum_insured")
    if inputs.basic_rate_per_mille is None:
        missing.append("basic_rate")
    if missing:
        return _base(rule, "MISSING_INPUT", "not calculated", missing_inputs=tuple(missing))
    assert inputs.sum_insured is not None
    if limit.currency != "INR" or inputs.sum_insured.currency != "INR":
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            review_reasons=("the amounts are not all in INR and the tariff states no exchange rate",),
        )
    if limit.amount <= 0:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=(f"{name} must be greater than zero",))
    if inputs.sum_insured.amount > _LARGE_PROJECT:
        return _base(
            rule,
            "NOT_APPLICABLE",
            "not calculated",
            review_reasons=(
                "sum insured is above Rs 100 crore; the annex charges the net rate on the sum insured and not on the limits selected for additional covers",
            ),
        )
    outcome = _base(
        rule,
        "SUCCESS",
        f"{text(factor * 100)}% of the basic rate on the limit selected",
        inputs={name: text(limit.amount)},
        limit=text(limit.amount),
    )
    _at_basic_rate(inputs, limit.amount, outcome, factor)
    return outcome


def _earthquake_excess_discount(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    """The discount on the earthquake premium alone for a higher earthquake excess."""
    multiple = inputs.earthquake_excess_multiple
    if multiple is None:
        return _base(rule, "NOT_APPLICABLE", "no higher earthquake excess was entered")
    if inputs.sum_insured is not None and inputs.sum_insured.currency == "INR":
        if inputs.sum_insured.amount > D((rule.limits or {})["maximum_sum_insured_inr"]):
            return _base(
                rule,
                "NOT_APPLICABLE",
                "not calculated",
                review_reasons=(
                    "sum insured is above Rs 100 crore, where the large-project annex states the order of discounts",
                ),
            )
    zone = (inputs.earthquake_zone or "").strip().upper()
    allowed = tuple((rule.limits or {}).get("zones") or ())
    if allowed and zone and zone not in allowed:
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            inputs={"earthquake_zone": zone},
            review_reasons=(
                f"the {rule.policy_type} clause grants this discount for risks in Zones {' and '.join(allowed)}; it does not say whether it applies to the Zone {zone} rate the workbook now charges",
            ),
        )
    if multiple <= 0:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=("an excess multiple must be greater than zero",))
    percent = _excess_discount(multiple, (rule.discounts_or_loadings or {})["steps"])
    if percent is None:
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            inputs={"earthquake_excess_multiple": text(multiple)},
            review_reasons=("the multiple is not one of the stated steps, and the tariff does not allow interpolation",),
        )
    return _base(
        rule,
        "SUCCESS",
        "discount_percent from the stated multiple, taken off the earthquake premium alone",
        inputs={"earthquake_excess_multiple": text(multiple), "discount_percent": text(percent)},
        rate=text(percent),
        rate_unit="percent_discount",
    )


def _loading_on_basic(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    """A loading on the basic rate for a cover the tariff extends by an extra premium."""
    rates = rule.rate_or_factor or {}
    selected = getattr(inputs, rates["selected_input"])
    if selected is not True:
        return _base(rule, "NOT_APPLICABLE", "the cover is not asked for", inputs={rates["selected_input"]: "NO" if selected is False else "not entered"})
    if inputs.sum_insured is None or inputs.basic_rate_per_mille is None:
        missing = [name for name, value in (("sum_insured", inputs.sum_insured), ("basic_rate", inputs.basic_rate_per_mille)) if value is None]
        return _base(rule, "MISSING_INPUT", "not calculated", missing_inputs=tuple(missing))
    if inputs.sum_insured.currency != "INR":
        return _base(rule, "NEEDS_REVIEW", "not calculated", review_reasons=("the sum insured is not in INR and no exchange rate is given",))
    if inputs.sum_insured.amount > _LARGE_PROJECT:
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            review_reasons=(
                "the loading is stated on the rate worked out under the tariff; above Rs 100 crore the annex sets the rate and does not mention this loading",
            ),
        )
    percent = D(rates["loading_percent"])
    rate = inputs.basic_rate_per_mille * percent / Decimal(100)
    premium = inputs.sum_insured.amount * rate / PER_MILLE
    return _base(
        rule,
        "SUCCESS",
        f"additional premium = sum insured × basic rate × {text(percent)}% / 1000",
        inputs={
            "sum_insured": text(inputs.sum_insured.amount),
            "basic_rate_per_mille": text(inputs.basic_rate_per_mille),
            "loading_percent": text(percent),
        },
        rate=text(rate),
        rate_unit="per_mille",
        premium=text(premium),
        currency="INR",
        excess=rates.get("excess_text"),
        rounding=ROUNDING,
        warnings=(_basic_rate_note(inputs),),
    )


def evaluate_share(rule: Rule, inputs: EvaluationInputs, referenced: RuleOutcome | None) -> RuleOutcome:
    """A premium stated as a share of the premium of another rule, such as cross liability on third-party cover."""
    rates = rule.rate_or_factor or {}
    selected = getattr(inputs, rates["selected_input"])
    if selected is not True:
        return _base(rule, "NOT_APPLICABLE", "the cover is not asked for", inputs={rates["selected_input"]: "NO" if selected is False else "not entered"})
    if referenced is None or referenced.status != "SUCCESS" or referenced.premium is None:
        return _base(
            rule,
            "MISSING_INPUT",
            "not calculated",
            missing_inputs=(f"premium of {rates['of_rule']}",),
            review_reasons=(f"this premium is a share of the {rates['of_rule']} premium, which was not rated",),
        )
    share = D(rates["share_percent"])
    premium = D(referenced.premium) * share / Decimal(100)
    return _base(
        rule,
        "SUCCESS",
        f"premium = {text(share)}% of the {rates['of_rule']} premium",
        inputs={f"{rates['of_rule']}_premium": referenced.premium, "share_percent": text(share)},
        rate=text(share),
        rate_unit="percent_of_premium",
        premium=text(premium),
        currency=referenced.currency or "INR",
        rounding=ROUNDING,
    )


def _per_mille_on_value(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    """A rate per mille on the value of one item, with a percentage excess subject to a minimum."""
    rates = rule.rate_or_factor or {}
    value = getattr(inputs, rates["value_input"])
    name = rates["value_name"]
    if value is None:
        return _base(rule, "NOT_APPLICABLE", f"no {name.replace('_', ' ')} was entered")
    if value.currency != "INR":
        return _base(rule, "NEEDS_REVIEW", "not calculated", review_reasons=("the value is not in INR and the tariff states amounts in rupees",))
    if value.amount <= 0:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=(f"{name} must be greater than zero",))
    rate = D(rates["rate_per_mille"])
    premium = value.amount * rate / PER_MILLE
    percent = D(rates["excess_percent"])
    minimum = D(rates["excess_minimum_inr"])
    raw = value.amount * percent / Decimal(100)
    excess = raw if raw > minimum else minimum
    return _base(
        rule,
        "SUCCESS",
        f"premium = {name} × {text(rate)} / 1000; excess = max({text(percent)}% of {name}, Rs {text(minimum)})",
        inputs={name: text(value.amount), "rate_per_mille": text(rate)},
        rate=text(rate),
        rate_unit="per_mille",
        premium=text(premium),
        currency="INR",
        excess=f"Rs {text(excess)}, over and above the policy excess",
        rounding=ROUNDING,
        intermediates={"percent_of_value": text(raw), "minimum": text(minimum)},
    )


def _aog_excess(rule: Rule, inputs: EvaluationInputs) -> RuleOutcome:
    """The minimum excess for claims from Acts of God perils, from the schedule row and the zone."""
    if inputs.tariff_risk_code is None:
        return _base(rule, "MISSING_INPUT", "not calculated", missing_inputs=("tariff_risk_code",))
    item, problem = find_item(rule.policy_type, inputs.tariff_risk_code)
    if item is None:
        return _base(rule, "INVALID_INPUT", "not calculated", review_reasons=(problem or "schedule row not found",))
    excess = item.excess or {}
    rates = rule.rate_or_factor or {}
    key = rates["schedule_column"]
    if key not in excess:
        return _base(
            rule,
            "NEEDS_REVIEW",
            "not calculated",
            inputs={"schedule_row": item.label},
            review_reasons=(f"the schedule row does not print the excess as an amount: {excess.get('as_printed', 'nothing printed')}",),
        )
    column = D(excess[key])
    shown = {"schedule_row": item.label, "schedule_minimum": text(column)}
    if rule.policy_type == "EAR":
        cap = D(rates["upper_limit_inr"])
        if column > cap:
            return _base(
                rule,
                "NEEDS_REVIEW",
                "not calculated",
                inputs=shown,
                review_reasons=("the testing period excess is above the stated upper limit, and the clause does not say which bound prevails",),
            )
        return _base(
            rule,
            "SUCCESS",
            "10% of the claim amount, minimum the testing period excess, upper limit Rs 5 crore",
            inputs=shown,
            excess=f"10% of the claim amount, minimum Rs {text(column)}, upper limit Rs {text(cap)}",
            currency="INR",
        )
    zone = (inputs.earthquake_zone or "").strip().upper()
    if not zone:
        return _base(rule, "MISSING_INPUT", "not calculated", inputs=shown, missing_inputs=("earthquake_zone",))
    zone_minimum = (rates.get("zone_minimums_inr") or {}).get(zone)
    if zone_minimum is None:
        minimum = column
        basis = f"Zone {zone}: the schedule's column 7 excess"
    elif inputs.earthquake_cover is False:
        minimum = column
        basis = f"Zone {zone} without earthquake cover: the schedule's column 7 excess for Acts of God perils other than earthquake"
    else:
        floor = D(zone_minimum)
        minimum = floor if floor > column else column
        basis = f"Zone {zone}: the higher of Rs {text(floor)} and the schedule's column 7 excess of Rs {text(column)}"
    return _base(
        rule,
        "SUCCESS",
        basis,
        inputs={**shown, "earthquake_zone": zone},
        excess=f"5% of the claim amount, minimum Rs {text(minimum)} per claim, for Acts of God perils and collapse",
        currency="INR",
    )
