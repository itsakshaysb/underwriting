from decimal import Decimal

from underwriting.tariff_engine.decimals import HUNDRED, ROUNDING, text
from underwriting.tariff_engine.models import MoneyAmount


def flat_excess(amount: Decimal, currency: str) -> dict:
    return {
        "status": "SUCCESS",
        "excess": amount,
        "currency": currency,
        "rounding": ROUNDING,
        "formula": f"excess = {text(amount)} {currency} each claim",
        "inputs": {"excess_each_claim": {"amount": text(amount), "currency": currency}},
    }


def percent_with_minimum(claim: MoneyAmount | None, percent_points: Decimal, minimum: Decimal, minimum_currency: str) -> dict:
    if claim is None:
        return {"status": "MISSING_INPUT", "missing": ["claim_amount"]}
    if claim.amount <= 0:
        return {"status": "INVALID_INPUT", "reason": "claim amount must be greater than zero"}
    if claim.currency != minimum_currency:
        return {
            "status": "NEEDS_REVIEW",
            "reason": f"the tariff minimum is {minimum_currency} and the claim currency is {claim.currency}; no exchange rate is stated",
        }
    raw = claim.amount * percent_points / HUNDRED
    excess = raw if raw >= minimum else minimum
    return {
        "status": "SUCCESS",
        "excess": excess,
        "currency": claim.currency,
        "rounding": ROUNDING,
        "formula": f"excess = max({text(percent_points)}% × claim_amount, {text(minimum)} {minimum_currency})",
        "inputs": {
            "claim_amount": {"amount": text(claim.amount), "currency": claim.currency},
            "percent_of_claim": text(percent_points),
            "minimum": {"amount": text(minimum), "currency": minimum_currency},
        },
        "intermediates": {"percent_of_claim": text(raw), "minimum": text(minimum)},
    }


def percent_of_amount(base: MoneyAmount | None, percent_points: Decimal, label: str) -> dict:
    if base is None:
        return {"status": "MISSING_INPUT", "missing": [label]}
    if base.amount < 0:
        return {"status": "INVALID_INPUT", "reason": f"{label} cannot be negative"}
    if not base.currency:
        return {"status": "INVALID_INPUT", "reason": f"{label} currency is required"}
    amount = base.amount * percent_points / HUNDRED
    return {
        "status": "SUCCESS",
        "amount": amount,
        "currency": base.currency,
        "rounding": ROUNDING,
        "formula": f"{label} × {text(percent_points)} / 100",
        "inputs": {
            label: {"amount": text(base.amount), "currency": base.currency},
            "percent": text(percent_points),
            "rate_unit": "percent",
        },
        "intermediates": {"result": text(amount)},
    }
