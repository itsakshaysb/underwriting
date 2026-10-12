from decimal import Decimal

from underwriting.tariff_engine.decimals import HUNDRED, text
from underwriting.tariff_engine.models import MoneyAmount

_HALF = Decimal("0.5")


def civil_works_share(
    civil: MoneyAmount | None,
    contract: MoneyAmount | None,
) -> dict:
    if civil is None or contract is None:
        missing = []
        if civil is None:
            missing.append("civil_works_value")
        if contract is None:
            missing.append("contract_value")
        return {"status": "MISSING_INPUT", "missing": missing}
    if civil.amount < 0 or contract.amount <= 0:
        return {"status": "INVALID_INPUT", "reason": "civil works and contract value must be positive amounts"}
    if civil.currency != contract.currency:
        return {
            "status": "INVALID_INPUT",
            "reason": "civil works value and contract value are in different currencies",
        }
    ratio = civil.amount / contract.amount
    return {
        "status": "SUCCESS",
        "ratio": ratio,
        "more_than_half": ratio > _HALF,
        "formula": "civil_works_value / contract_value > 1/2",
        "inputs": {
            "civil_works_value": {"amount": text(civil.amount), "currency": civil.currency},
            "contract_value": {"amount": text(contract.amount), "currency": contract.currency},
            "threshold": "more than 50% of the total contract value",
        },
        "intermediates": {
            "share": text(ratio),
            "share_percent": text(ratio * HUNDRED),
            "half": text(_HALF),
        },
    }
