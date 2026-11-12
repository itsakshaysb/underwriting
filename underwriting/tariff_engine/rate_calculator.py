from decimal import Decimal

from underwriting.tariff_engine.decimals import HUNDRED, PER_MILLE, ROUNDING, text
from underwriting.tariff_engine.models import MoneyAmount

_MONTHS = Decimal(12)


def per_mille_amount(base: Decimal, rate_per_mille: Decimal, year_fraction: Decimal) -> Decimal:
    return base * rate_per_mille / PER_MILLE * year_fraction


def percent_amount(base: Decimal, percent_points: Decimal) -> Decimal:
    return base * percent_points / HUNDRED


_OVER_PERIOD = (
    "the tariff says the earthquake rate should be reworked when the overall period exceeds 12 months and gives no formula"
)


def year_fraction(
    count: int | None,
    unit: str | None,
    full_months: int,
    over_period_reason: str = _OVER_PERIOD,
    beyond_full_period: str = "REVIEW",
) -> dict:
    if count is None or unit is None:
        return {"status": "MISSING_INPUT", "missing": ["project_duration"]}
    if count < 0:
        return {"status": "INVALID_INPUT", "reason": "project duration cannot be negative"}
    if count == 0:
        return {"status": "INVALID_INPUT", "reason": "project duration must be greater than zero"}
    unit_name = unit.casefold().rstrip("s")
    if unit_name == "month":
        months = Decimal(count)
    elif unit_name == "year":
        months = Decimal(count) * _MONTHS
    elif unit_name == "day":
        return {
            "status": "NEEDS_REVIEW",
            "reason": "the tariff states pro-rata for a period shorter than one year and does not state the day count",
        }
    else:
        return {"status": "INVALID_INPUT", "reason": f"duration unit {unit} is not a month, year, or day"}
    full = Decimal(full_months)
    if months > full and beyond_full_period == "PRO_RATA":
        fraction = months / full
        return {
            "status": "SUCCESS",
            "months": months,
            "fraction": fraction,
            "formula": f"{text(months)} / {full_months}",
            "note": f"the period is longer than {full_months} months and is charged pro-rata for the whole period, as the rule is set to do",
        }
    if months > full:
        return {
            "status": "NEEDS_REVIEW",
            "reason": over_period_reason,
            "months": text(months),
        }
    fraction = months / full
    return {"status": "SUCCESS", "months": months, "fraction": fraction, "formula": f"{text(months)} / {full_months}"}


def earthquake_premium(
    zone: str | None,
    sum_insured: MoneyAmount | None,
    count: int | None,
    unit: str | None,
    zones: dict[str, dict[str, str]],
    full_months: int,
    occupancy: str | None = None,
    over_period_reason: str = _OVER_PERIOD,
    beyond_full_period: str = "REVIEW",
) -> dict:
    missing = []
    if sum_insured is None:
        missing.append("sum_insured")
    if zone is None:
        missing.append("earthquake_zone")
    if occupancy is None:
        missing.append("earthquake_occupancy")
    if count is None or unit is None:
        missing.append("project_duration")
    if missing:
        return {"status": "MISSING_INPUT", "missing": missing}
    assert sum_insured is not None
    if sum_insured.amount <= 0:
        return {"status": "INVALID_INPUT", "reason": "sum insured must be greater than zero"}
    if not sum_insured.currency:
        return {"status": "INVALID_INPUT", "reason": "sum insured currency is required"}
    code = zone.strip().upper()
    if code not in zones:
        return {
            "status": "NEEDS_REVIEW",
            "reason": f"earthquake zone {zone} is not Zone I, II, III, or IV in the earthquake rate table",
        }
    assert occupancy is not None
    if occupancy not in zones[code]:
        return {
            "status": "INVALID_INPUT",
            "reason": f"earthquake occupancy {occupancy} is not INDUSTRIAL or NON_INDUSTRIAL",
        }
    period = year_fraction(count, unit, full_months, over_period_reason, beyond_full_period)
    if period["status"] != "SUCCESS":
        return period
    rate = Decimal(zones[code][occupancy])
    premium = per_mille_amount(sum_insured.amount, rate, period["fraction"])
    return {
        "status": "SUCCESS",
        "rate": rate,
        "rate_unit": "per_mille_per_annum",
        "premium": premium,
        "currency": sum_insured.currency,
        "rounding": ROUNDING,
        "formula": "sum_insured × rate_per_mille / 1000 × (months / 12)",
        "inputs": {
            "sum_insured": {"amount": text(sum_insured.amount), "currency": sum_insured.currency, "unit": sum_insured.currency},
            "earthquake_zone": code,
            "earthquake_occupancy": occupancy,
            "project_duration": {"count": count, "unit": unit, "months": text(period["months"])},
            "rate_per_mille_per_annum": text(rate),
            "year_fraction": text(period["fraction"]),
        },
        "intermediates": {
            "annual_premium": text(per_mille_amount(sum_insured.amount, rate, Decimal(1))),
            "year_fraction": text(period["fraction"]),
        },
        "notes": [period["note"]] if "note" in period else [],
    }


def escalation_chargeable_base(
    sum_insured: MoneyAmount | None,
    percent: Decimal | None,
    amount: MoneyAmount | None,
    *,
    amount_allowed: bool,
    cap_percent: Decimal,
    charge_percent: Decimal,
) -> dict:
    if sum_insured is None:
        return {"status": "MISSING_INPUT", "missing": ["sum_insured"]}
    if sum_insured.amount <= 0:
        return {"status": "INVALID_INPUT", "reason": "sum insured must be greater than zero"}
    if percent is None and amount is None:
        return {"status": "MISSING_INPUT", "missing": ["escalation_percentage"]}
    if not amount_allowed and percent is None:
        return {
            "status": "NEEDS_REVIEW",
            "reason": "the EAR tariff says the escalation limit shall be expressed in percentage",
        }
    if percent is not None and percent < 0:
        return {"status": "INVALID_INPUT", "reason": "escalation percentage cannot be negative"}
    if amount is not None and amount.amount < 0:
        return {"status": "INVALID_INPUT", "reason": "escalation amount cannot be negative"}
    if amount is not None and amount.currency != sum_insured.currency:
        return {"status": "INVALID_INPUT", "reason": "escalation amount and sum insured use different currencies"}
    cap_amount = percent_amount(sum_insured.amount, cap_percent)
    if percent is not None:
        requested = percent_amount(sum_insured.amount, percent)
        if amount is not None and amount.amount != requested:
            return {
                "status": "NEEDS_REVIEW",
                "reason": "the escalation percentage and the escalation amount do not describe the same sum",
            }
        stated = requested
        stated_label = "percentage"
    else:
        assert amount is not None
        stated = amount.amount
        stated_label = "amount"
    capped = stated if stated <= cap_amount else cap_amount
    chargeable = percent_amount(capped, charge_percent)
    return {
        "status": "SUCCESS",
        "chargeable_base": chargeable,
        "currency": sum_insured.currency,
        "rounding": ROUNDING,
        "formula": "chargeable_base = 50% × min(escalation_amount, 50% × sum_insured)",
        "inputs": {
            key: value
            for key, value in {
                "sum_insured": {"amount": text(sum_insured.amount), "currency": sum_insured.currency},
                "escalation_basis": stated_label,
                "escalation_percent": None if percent is None else text(percent),
                "escalation_before_cap": text(stated),
                "cap_percent_of_sum_insured": text(cap_percent),
                "charge_percent_of_escalation": text(charge_percent),
            }.items()
            if value is not None
        },
        "intermediates": {
            "escalation_before_cap": text(stated),
            "cap": text(cap_amount),
            "escalation_after_cap": text(capped),
            "chargeable_base": text(chargeable),
        },
        "warnings": [
            "the rupee premium is not calculated because the prescribed basic rate schedule is not a verified rule"
        ],
    }
