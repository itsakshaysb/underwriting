"""Add up the premium lines the tariff engine produced. Nothing here sets a rate; it only sums rule results."""

from dataclasses import dataclass
from decimal import Decimal

from underwriting.addon_engine.engine import AddOnResult
from underwriting.tariff_engine.decimals import CRORE, PER_MILLE
from underwriting.tariff_engine.models import EvaluationInputs, RuleOutcome, TariffRun

_STANDARD = (
    ("{p}_basic_rate_schedule", "Basic premium", True),
    ("{p}_escalation_chargeable_base", "Escalation", True),
    ("{eq}", "Earthquake (fire and shock)", False),
    ("{p}_debris_removal", "Debris removal", True),
    ("{p}_tpl_limit", "Third-party liability", True),
    ("{p}_surrounding_property", "Surrounding property", True),
    ("{p}_air_freight", "Air freight", False),
    ("{p}_additional_customs_duty", "Additional customs duty", False),
)
_LARGE = (
    ("{p}_large_project_net_rate", "Net rate premium (large-project annex)", False),
    ("{eq}", "Earthquake (fire and shock)", False),
)
_EARTHQUAKE = {"CAR": "car_earthquake_additional_rate", "EAR": "ear_earthquake_additional_premium"}
_BLOCKING = {"NEEDS_REVIEW", "INVALID_INPUT", "INELIGIBLE", "SOURCE_UNCLEAR", "NOT_IMPLEMENTED"}


@dataclass(frozen=True)
class PremiumLine:
    rule_id: str
    label: str
    status: str
    premium: str | None
    after_discount: str | None
    included: bool
    note: str

    def as_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "label": self.label,
            "status": self.status,
            "premium": self.premium,
            "after_discount": self.after_discount,
            "included": self.included,
            "note": self.note,
        }


@dataclass(frozen=True)
class PremiumSummary:
    regime: str
    lines: tuple[PremiumLine, ...]
    discount_percent: str | None
    total: str | None
    currency: str | None
    basic_premium_rated: bool
    attention: tuple[str, ...]
    statement: str

    def as_dict(self) -> dict:
        return {
            "regime": self.regime,
            "lines": [line.as_dict() for line in self.lines],
            "higher_excess_discount_percent": self.discount_percent,
            "total": self.total,
            "currency": self.currency,
            "basic_premium_rated": self.basic_premium_rated,
            "attention": list(self.attention),
            "statement": self.statement,
        }


def summarise_premium(run: TariffRun, inputs: EvaluationInputs, addons: AddOnResult) -> PremiumSummary:
    policy = run.policy_type
    prefix = policy.lower()
    by_id = {item.rule_id: item for item in run.results}
    regime = _regime(inputs)
    if regime == "UNKNOWN":
        return PremiumSummary(regime, (), None, None, None, False, ("the sum insured is not established in rupees",), "No premium was calculated.")
    if regime == "OUT_OF_TARIFF":
        return PremiumSummary(
            regime, (), None, None, None, False,
            ("the sum insured is above Rs 1500 crore; the tariff says such projects go out of tariff",),
            "No premium was calculated.",
        )
    plan = _STANDARD if regime == "STANDARD" else _LARGE
    discount = _discount(by_id.get(f"{prefix}_higher_excess_discount")) if regime == "STANDARD" else None
    lines: list[PremiumLine] = []
    attention: list[str] = []
    total = Decimal(0)
    core_rated = False
    for position, (template, label, at_basic_rate) in enumerate(plan):
        rule_id = template.format(p=prefix, eq=_EARTHQUAKE[policy])
        outcome = by_id.get(rule_id)
        if outcome is None:
            continue
        line = _line(outcome, label, discount if at_basic_rate else None)
        lines.append(line)
        if line.included:
            total += Decimal(line.after_discount or line.premium or "0")
            if position == 0:
                core_rated = True
        elif outcome.status in _BLOCKING:
            attention.append(f"{label}: {line.note}")
        elif position == 0:
            attention.append(f"{label}: {line.note}")
    if regime == "LARGE_PROJECT" and core_rated and inputs.sum_insured is not None:
        extras = Decimal(addons.extras_per_mille)
        if extras > 0:
            amount = inputs.sum_insured.amount * extras / PER_MILLE
            total += amount
            lines.append(
                PremiumLine(
                    "annex_additional_cover_extras",
                    "Extra rates for additional covers (annex)",
                    "SUCCESS",
                    text(amount),
                    None,
                    True,
                    f"{addons.extras_per_mille} per mille on the sum insured, for requested covers with a single group code",
                )
            )
        attention.extend(f"annex extra not added: {item}" for item in addons.extras_pending)
    if discount is None and regime == "STANDARD" and core_rated:
        attention.append("no higher-excess discount was applied because no excess multiple was established")
    if core_rated:
        statement = (
            "The total adds only the lines that were rated. It is an indicative tariff figure for an underwriter to review, "
            "not a quotation."
        )
    else:
        statement = "The basic premium was not rated, so no total is given."
    return PremiumSummary(
        regime=regime,
        lines=tuple(lines),
        discount_percent=text(discount) if discount is not None else None,
        total=text(total) if core_rated else None,
        currency="INR" if core_rated else None,
        basic_premium_rated=core_rated,
        attention=tuple(attention),
        statement=statement,
    )


def text(value: Decimal) -> str:
    """An exact amount without trailing zeros."""
    shown = format(value.normalize(), "f")
    return shown if shown != "-0" else "0"


def _regime(inputs: EvaluationInputs) -> str:
    if inputs.sum_insured is None or inputs.sum_insured.currency != "INR":
        return "UNKNOWN"
    crores = inputs.sum_insured.amount / CRORE
    if crores > 1500:
        return "OUT_OF_TARIFF"
    if crores > 100:
        return "LARGE_PROJECT"
    return "STANDARD"


def _discount(outcome: RuleOutcome | None) -> Decimal | None:
    if outcome is None or outcome.status != "SUCCESS":
        return None
    percent = outcome.inputs.get("discount_percent")
    return Decimal(str(percent)) if percent is not None else None


def _line(outcome: RuleOutcome, label: str, discount: Decimal | None) -> PremiumLine:
    if outcome.status == "SUCCESS" and outcome.premium is not None:
        after = None
        note = outcome.formula
        if discount is not None and discount > 0:
            after = text(Decimal(outcome.premium) * (Decimal(1) - discount / Decimal(100)))
            note = f"{note}; less {text(discount)}% higher-excess discount"
        return PremiumLine(outcome.rule_id, label, outcome.status, text(Decimal(outcome.premium)), after, True, note)
    if outcome.status == "SUCCESS":
        note = "; ".join(outcome.warnings) or "the rule gives no premium"
    elif outcome.missing_inputs:
        note = "not rated, missing: " + ", ".join(outcome.missing_inputs)
    else:
        note = "; ".join(outcome.review_reasons) or outcome.status
    return PremiumLine(outcome.rule_id, label, outcome.status, None, None, False, note)
