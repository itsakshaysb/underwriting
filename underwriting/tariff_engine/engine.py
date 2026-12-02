from dataclasses import replace
from decimal import Decimal

from underwriting.tariff_engine.models import EvaluationInputs, Rule, RuleOutcome, TariffRun
from underwriting.tariff_engine.rule_evaluator import evaluate_rule, evaluate_share, ineligible_copy
from underwriting.tariff_engine.rule_loader import load_rules

_ELIGIBILITY = {"civil_works_eligibility", "jurisdiction_india"}
_CATALOG: tuple[Rule, ...] | None = None


def catalog() -> tuple[Rule, ...]:
    global _CATALOG
    if _CATALOG is None:
        _CATALOG = load_rules()
    return _CATALOG


def evaluate(
    policy_type: str,
    inputs: EvaluationInputs,
    rules: tuple[Rule, ...] | None = None,
    requested: tuple[str, ...] | None = None,
    case_id: str | None = None,
) -> TariffRun:
    loaded = catalog() if rules is None else rules
    outcomes: list[RuleOutcome] = []
    chosen: list[Rule] = []
    if requested is None:
        chosen = [rule for rule in loaded if rule.policy_type == policy_type]
    else:
        by_id = {rule.rule_id: rule for rule in loaded}
        for rule_id in requested:
            rule = by_id.get(rule_id)
            if rule is None or rule.policy_type != policy_type:
                outcomes.append(
                    RuleOutcome(
                        rule_id=rule_id,
                        policy_type=policy_type,
                        topic="unknown",
                        status="RULE_NOT_FOUND",
                        verification_status="RULE_NOT_FOUND",
                        inputs={},
                        formula="not calculated",
                        source={},
                        review_reasons=(f"{rule_id} is not a {policy_type} rule",),
                    )
                )
            else:
                chosen.append(rule)
    inputs = _with_schedule_rate(policy_type, inputs, loaded)
    eligibility = [rule for rule in chosen if rule.calculation_method in _ELIGIBILITY]
    rest = [rule for rule in chosen if rule.calculation_method not in _ELIGIBILITY]
    eligibility_outcomes = [evaluate_rule(rule, inputs) for rule in eligibility]
    blocker = next((item for item in eligibility_outcomes if item.status == "INELIGIBLE"), None)
    outcomes.extend(eligibility_outcomes)
    start = len(outcomes)
    shares: list[tuple[int, Rule]] = []
    for rule in rest:
        if blocker is not None and rule.verification_status.value == "VERIFIED":
            reason = blocker.review_reasons[0] if blocker.review_reasons else "the tariff jurisdiction is not met"
            outcomes.append(ineligible_copy(rule, reason))
        elif rule.calculation_method == "share_of_rule_premium":
            shares.append((len(outcomes), rule))
            outcomes.append(None)
        else:
            outcomes.append(evaluate_rule(rule, inputs))
    by_id = {item.rule_id: item for item in outcomes[start:] if item is not None}
    catalogue = {rule.rule_id: rule for rule in loaded}
    for position, rule in shares:
        target = (rule.rate_or_factor or {}).get("of_rule")
        referenced = by_id.get(target)
        if referenced is None and target in catalogue:
            referenced = evaluate_rule(catalogue[target], inputs)
        outcomes[position] = evaluate_share(rule, inputs, referenced)
    return _run(case_id, policy_type, inputs, tuple(outcomes))


def _with_schedule_rate(policy_type: str, inputs: EvaluationInputs, loaded: tuple[Rule, ...]) -> EvaluationInputs:
    """Give the other rules the basic rate that the schedule row yields. A schedule rate is used before an entered one."""
    for rule in loaded:
        if rule.policy_type != policy_type or rule.calculation_method != "schedule_basic_rate":
            continue
        basic = evaluate_rule(rule, inputs)
        if basic.status == "SUCCESS" and basic.rate is not None:
            derived = dict(inputs.derived)
            derived["basic_rate_per_mille"] = f"{basic.rate} from schedule row {inputs.tariff_risk_code}"
            return replace(
                inputs,
                basic_rate_per_mille=Decimal(basic.rate),
                basic_rate_origin="schedule",
                derived=derived,
            )
    if inputs.basic_rate_per_mille is not None and inputs.basic_rate_origin is None:
        return replace(inputs, basic_rate_origin="entered")
    return inputs


def inventory(rules: tuple[Rule, ...] | None = None) -> dict[str, list[str]]:
    loaded = catalog() if rules is None else rules
    groups = {
        "verified": [],
        "needs_review": [],
        "not_implemented": [],
        "source_unclear": [],
    }
    names = {
        "VERIFIED": "verified",
        "NEEDS_REVIEW": "needs_review",
        "NOT_IMPLEMENTED": "not_implemented",
        "SOURCE_UNCLEAR": "source_unclear",
    }
    for rule in loaded:
        groups[names[rule.verification_status.value]].append(rule.rule_id)
    return groups


def _run(case_id: str | None, policy_type: str, inputs: EvaluationInputs, results: tuple[RuleOutcome, ...]) -> TariffRun:
    missing: list[str] = []
    warnings: list[str] = []
    reasons: list[str] = []
    for name, status in inputs.blocked.items():
        reasons.append(f"{name} is {status} and was not used as a calculation input")
    for item in results:
        for name in item.missing_inputs:
            label = f"{item.rule_id}: {name}"
            if label not in missing:
                missing.append(label)
        warnings.extend(item.warnings)
        reasons.extend(item.review_reasons)
    return TariffRun(
        case_id=case_id,
        policy_type=policy_type,
        calculation_status=_status(results),
        rules_evaluated=tuple(item.rule_id for item in results),
        results=results,
        missing_inputs=tuple(missing),
        warnings=tuple(dict.fromkeys(warnings)),
        review_reasons=tuple(dict.fromkeys(reasons)),
        manual_inputs=dict(inputs.manual),
        derived_inputs=dict(inputs.derived),
    )


def _status(results: tuple[RuleOutcome, ...]) -> str:
    if not results:
        return "RULE_NOT_FOUND"
    if any(item.status == "INELIGIBLE" and item.topic == "eligibility" for item in results):
        return "INELIGIBLE"
    active = [item.status for item in results if item.status != "NOT_APPLICABLE"]
    if not active:
        return "NOT_APPLICABLE"
    if all(status == "SUCCESS" for status in active):
        return "SUCCESS"
    if any(status == "SUCCESS" for status in active):
        return "PARTIAL"
    if all(status == "MISSING_INPUT" for status in active):
        return "MISSING_INPUT"
    if all(status == "INVALID_INPUT" for status in active):
        return "INVALID_INPUT"
    if all(status == "RULE_NOT_FOUND" for status in active):
        return "RULE_NOT_FOUND"
    return "NEEDS_REVIEW"
