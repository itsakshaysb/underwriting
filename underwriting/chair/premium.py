"""Add up the premium lines the tariff engine produced. Nothing here sets a rate; it only sums rule results."""

from dataclasses import dataclass
from decimal import Decimal

from underwriting.addon_engine.engine import AddOnResult
from underwriting.tariff_engine.decimals import CRORE, PER_MILLE
from underwriting.tariff_engine.models import EvaluationInputs, RuleOutcome, TariffRun

# (rule, label, which discount applies to the line, hide the line when the cover is not asked for)
# "basic": the higher-excess discount, which the tariff allows on the basic rate and on the additional covers
#          charged at it. "earthquake": the discount for a higher earthquake excess, on the earthquake premium alone.
_STANDARD = (
    ("{p}_basic_rate_schedule", "Basic premium", "basic", False),
    ("{p}_escalation_chargeable_base", "Escalation", "basic", False),
    ("{eq}", "Earthquake (fire and shock)", "earthquake", False),
    ("{p}_debris_removal", "Debris removal", "basic", False),
    ("{p}_tpl_limit", "Third-party liability", "basic", False),
    ("ear_cross_liability", "Cross liability (50% of the third-party premium)", "basic", True),
    ("{p}_surrounding_property", "Surrounding property", "basic", False),
    ("{p}_express_freight", "Express freight, overtime and holiday wages", "basic", False),
    ("car_glass_breakage", "Breakage of glass (25% loading)", None, True),
    ("ear_catalyst_hot_testing", "Catalyst during hot testing", None, True),
    ("{p}_air_freight", "Air freight", None, False),
    ("{p}_additional_customs_duty", "Additional customs duty", None, False),
)
_LARGE = (
    ("{p}_large_project_net_rate", "Net rate premium (large-project annex)", None, False),
    ("{eq}", "Earthquake (fire and shock)", "earthquake", False),
)
_EXCESS_LABELS = {
    "basic_rate": "Claims under the rate schedule row",
    "excess": "Acts of God perils",
    "storage": "Storage",
    "air_freight": "Air freight",
    "customs_duty": "Additional customs duty",
    "fire_protection": "Fire and explosion at an unprotected site",
    "glass_breakage": "Glass items",
    "catalyst": "Catalyst during hot testing",
}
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
    excesses: tuple[tuple[str, str, str], ...] = ()
    earthquake_discount_percent: str | None = None

    def as_dict(self) -> dict:
        return {
            "excesses": [{"applies_to": label, "excess": excess, "rule_id": rule_id} for label, excess, rule_id in self.excesses],
            "earthquake_excess_discount_percent": self.earthquake_discount_percent,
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
    earthquake_discount = _discount(by_id.get(f"{prefix}_earthquake_excess_discount"))
    discounts = {"basic": discount, "earthquake": earthquake_discount}
    lines: list[PremiumLine] = []
    attention: list[str] = []
    total = Decimal(0)
    core_rated = False
    for position, (template, label, discount_kind, optional) in enumerate(plan):
        rule_id = template.format(p=prefix, eq=_EARTHQUAKE[policy])
        outcome = by_id.get(rule_id)
        if outcome is None:
            continue
        if optional and outcome.status == "NOT_APPLICABLE":
            continue
        line = _line(outcome, label, discounts.get(discount_kind) if discount_kind else None)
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
        excesses=excess_lines(run),
        earthquake_discount_percent=text(earthquake_discount) if earthquake_discount is not None else None,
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


def excess_lines(run: TariffRun) -> tuple[tuple[str, str, str], ...]:
    """The excesses the tariff rules established for the case, each with the rule that states it."""
    found = []
    for outcome in run.results:
        if outcome.status != "SUCCESS" or not outcome.excess:
            continue
        label = _EXCESS_LABELS.get(outcome.topic, outcome.topic.replace("_", " ").capitalize())
        excess = f"Rs {outcome.excess} each claim" if outcome.excess.replace(".", "", 1).isdigit() else outcome.excess
        found.append((label, excess, outcome.rule_id))
    return tuple(found)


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
