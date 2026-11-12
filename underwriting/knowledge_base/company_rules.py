"""Apply a company's hard limits to a case: treaty capacity, authority levels, referred and excluded risks.

A limit is a rule, not a search result, so it is applied exactly. Each limit names the clause that states it.
Nothing here accepts or declines; a limit that is crossed becomes a referral reason.
"""

from dataclasses import dataclass
from decimal import Decimal

from underwriting.knowledge_base.corpus import company_rules
from underwriting.tariff_engine.decimals import CRORE, text
from underwriting.tariff_engine.models import EvaluationInputs
from underwriting.tariff_engine.schedule import find_item


@dataclass(frozen=True)
class CompanyFinding:
    code: str
    detail: str
    clause_id: str
    refers: bool

    def as_dict(self) -> dict:
        return {"code": self.code, "detail": self.detail, "clause_id": self.clause_id, "raises_referral": self.refers}


@dataclass(frozen=True)
class CompanyCheck:
    company: str
    fictional: bool
    authority_level: str | None
    findings: tuple[CompanyFinding, ...]

    def as_dict(self) -> dict:
        return {
            "company": self.company,
            "fictional_sample": self.fictional,
            "authority_level_needed": self.authority_level,
            "findings": [finding.as_dict() for finding in self.findings],
        }


def _crore(amount: Decimal) -> str:
    return f"Rs {text((amount / CRORE).normalize())} crore"


def check_company_rules(policy_type: str, inputs: EvaluationInputs) -> CompanyCheck | None:
    rules = company_rules()
    if rules is None:
        return None
    findings: list[CompanyFinding] = []
    level = None
    insured = inputs.sum_insured if inputs.sum_insured is not None and inputs.sum_insured.currency == "INR" else None
    if insured is not None:
        for step in rules.get("authority", []):
            if insured.amount <= Decimal(step["max_sum_insured_inr"]):
                level = step["level"]
                findings.append(
                    CompanyFinding(
                        "AUTHORITY_LEVEL",
                        f"a sum insured of {_crore(insured.amount)} is within the authority of: {step['level']}",
                        step["clause_id"],
                        False,
                    )
                )
                break
        else:
            steps = rules.get("authority", [])
            if steps:
                findings.append(
                    CompanyFinding(
                        "ABOVE_EVERY_AUTHORITY",
                        f"a sum insured of {_crore(insured.amount)} is above the highest authority level listed",
                        steps[-1]["clause_id"],
                        True,
                    )
                )
        capacity = rules.get("treaty_capacity")
        if capacity and insured.amount > Decimal(capacity["sum_insured_inr"]):
            findings.append(
                CompanyFinding(
                    "ABOVE_TREATY_CAPACITY",
                    f"a sum insured of {_crore(insured.amount)} is above the treaty capacity of "
                    f"{_crore(Decimal(capacity['sum_insured_inr']))}",
                    capacity["clause_id"],
                    True,
                )
            )
    months = _months(inputs)
    period = rules.get("treaty_period")
    if period and months is not None and months > int(period["max_months"]):
        findings.append(
            CompanyFinding(
                "PERIOD_ABOVE_TREATY",
                f"a policy period of {months} months is longer than the {period['max_months']} months the treaty covers",
                period["clause_id"],
                True,
            )
        )
    liability = rules.get("third_party_limit")
    if liability and inputs.requested_tpl is not None and inputs.requested_tpl.currency == "INR":
        if inputs.requested_tpl.amount > Decimal(liability["max_inr"]):
            findings.append(
                CompanyFinding(
                    "THIRD_PARTY_ABOVE_TREATY",
                    f"a third-party limit of {_crore(inputs.requested_tpl.amount)} is above the "
                    f"{_crore(Decimal(liability['max_inr']))} the treaty covers",
                    liability["clause_id"],
                    True,
                )
            )
    if inputs.tariff_risk_code:
        item, _problem = find_item(policy_type, inputs.tariff_risk_code)
        for row in rules.get("schedule_rows", {}).get(policy_type, []):
            if item is not None and row["item_id"] == item.item_id:
                excluded = row["effect"] == "EXCLUDED_FROM_TREATY"
                findings.append(
                    CompanyFinding(
                        "RISK_EXCLUDED_FROM_TREATY" if excluded else "RISK_TO_BE_REFERRED",
                        f"rate schedule row {item.item_id} ({row['why']}) is "
                        + ("excluded from the treaty" if excluded else "to be referred"),
                        row["clause_id"],
                        True,
                    )
                )
    testing = rules.get("testing_period")
    if testing and policy_type == "EAR" and inputs.testing_count is not None and inputs.testing_unit:
        if inputs.testing_unit.casefold().rstrip("s") == "month" and inputs.testing_count > int(testing["refer_above_months"]):
            findings.append(
                CompanyFinding(
                    "TESTING_PERIOD_TO_BE_REFERRED",
                    f"a testing period of {inputs.testing_count} months is longer than {testing['refer_above_months']} months",
                    testing["clause_id"],
                    True,
                )
            )
    escalation = rules.get("escalation")
    if escalation and inputs.escalation_percent is not None:
        if inputs.escalation_percent > Decimal(escalation["refer_above_percent"]):
            findings.append(
                CompanyFinding(
                    "ESCALATION_TO_BE_REFERRED",
                    f"escalation of {text(inputs.escalation_percent)}% is above {escalation['refer_above_percent']}%",
                    escalation["clause_id"],
                    True,
                )
            )
    return CompanyCheck(rules.get("company", "company"), bool(rules.get("fictional")), level, tuple(findings))


def _months(inputs: EvaluationInputs) -> int | None:
    if inputs.duration_count is None or inputs.duration_unit is None:
        return None
    unit = inputs.duration_unit.casefold().rstrip("s")
    if unit == "month":
        return inputs.duration_count
    if unit == "year":
        return inputs.duration_count * 12
    return None
