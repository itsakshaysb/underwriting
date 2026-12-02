"""Compare the selected policy type with what the tariff jurisdiction clauses say. It suggests; it never changes the case."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from underwriting.tariff_engine.decimals import text
from underwriting.tariff_engine.eligibility import civil_works_share
from underwriting.tariff_engine.models import EvaluationInputs

SOURCE = (
    "master-files/CAR.DOC, General Regulations 1. JURISDICTION: this applies to all Risks located in India, "
    "for which the value of the Civil Works involved is more than 50 % of the total contract value"
)


@dataclass(frozen=True)
class PolicyClassification:
    selected: str
    indicated: str
    status: str
    civil_works_share_percent: str | None
    reasons: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "selected": self.selected,
            "indicated": self.indicated,
            "status": self.status,
            "civil_works_share_percent": self.civil_works_share_percent,
            "reasons": list(self.reasons),
            "source": SOURCE,
        }


def shown_percent(exact: Decimal) -> str:
    """The share for display, to two decimals. The comparison with 50% uses the exact value.

    Where two decimals would show 50.00 for a share that is not exactly half, the exact figure is shown,
    so the text never reads "50.00%, which is more than 50%".
    """
    rounded = exact.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if rounded == 50 and exact != 50:
        return text(exact)
    return text(rounded.normalize()) if rounded == rounded.to_integral_value() else text(rounded)


def classify_policy(selected: str, inputs: EvaluationInputs) -> PolicyClassification:
    share = civil_works_share(inputs.civil_works_value, inputs.contract_value)
    if share["status"] != "SUCCESS":
        reason = share.get("reason") or (
            "civil works value and contract value are both needed to compare the case with the CAR jurisdiction clause"
        )
        return PolicyClassification(selected, "UNKNOWN", "UNKNOWN", None, (reason,))
    percent = shown_percent(share["ratio"] * 100)
    if share["more_than_half"]:
        indicated = "CAR"
        basis = f"civil works are {percent}% of the contract value, which is more than 50%"
    else:
        indicated = "NOT_CAR"
        basis = f"civil works are {percent}% of the contract value, which is not more than 50%"
    if selected == "CAR" and indicated == "CAR":
        return PolicyClassification(selected, indicated, "CONSISTENT", percent, (basis,))
    if selected == "EAR" and indicated == "NOT_CAR":
        return PolicyClassification(selected, indicated, "CONSISTENT", percent, (basis,))
    if selected == "CAR":
        detail = "the case is opened as CAR, and the CAR tariff applies only where civil works are more than 50% of the contract value"
    else:
        detail = "the case is opened as EAR, and the CAR tariff says it applies where civil works are more than 50% of the contract value"
    return PolicyClassification(selected, indicated, "DISCREPANCY", percent, (basis, detail))
