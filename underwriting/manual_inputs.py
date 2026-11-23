"""Values a person enters for a case. They are kept apart from the facts extracted from documents."""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from underwriting.tariff_engine.models import EvaluationInputs, MoneyAmount

_ZONES = ("I", "II", "III", "IV")
_OCCUPANCIES = ("INDUSTRIAL", "NON_INDUSTRIAL")
_FLAGS = ("YES", "NO")


@dataclass(frozen=True)
class ManualField:
    name: str
    label: str
    kind: str
    replaces: str | None = None
    choices: tuple[str, ...] = ()


FIELDS: tuple[ManualField, ...] = (
    ManualField("tariff_risk_code", "Rate schedule row (item id or risk code)", "row", "tariff_risk_code"),
    ManualField("sum_insured", "Sum insured (INR)", "money", "sum_insured"),
    ManualField("contract_value", "Contract value (INR)", "money", "contract_value"),
    ManualField("civil_works_value", "Civil works value (INR)", "money", "civil_works_value"),
    ManualField("erected_value", "Completely erected value (INR)", "money", "erected_value"),
    ManualField("project_months", "Policy period in months, including testing", "whole", "project_duration"),
    ManualField("testing_months", "Testing period in months (0 for none)", "whole", "testing_period"),
    ManualField("location_in_india", "Risk located in India", "choice", None, _FLAGS),
    ManualField("pincode", "Site pincode", "pincode", None),
    ManualField("earthquake_zone", "Earthquake zone", "choice", "earthquake_zone", _ZONES),
    ManualField("earthquake_occupancy", "Earthquake occupancy", "choice", "earthquake_occupancy", _OCCUPANCIES),
    ManualField("earthquake_cover", "Earthquake cover asked for", "choice", "earthquake_cover", _FLAGS),
    ManualField(
        "earthquake_excess_multiple",
        "Earthquake excess opted, as a multiple of the minimum (1 = minimum)",
        "decimal",
        None,
    ),
    ManualField("escalation_percent", "Escalation (% of sum insured)", "decimal", "escalation_percentage"),
    ManualField("third_party_limit", "Third-party liability limit requested (INR)", "money", "third_party_liability"),
    ManualField("debris_removal_limit", "Debris removal limit (INR)", "money", "debris_removal_limit"),
    ManualField("surrounding_property_limit", "Surrounding property limit (INR)", "money", "surrounding_property_limit"),
    ManualField("air_freight_indemnity", "Air freight indemnity selected (INR)", "money", "air_freight"),
    ManualField("additional_customs_duty", "Additional customs duty amount selected (INR)", "money", "customs_duty"),
    ManualField("cpm_sum_insured", "Contractor's plant and machinery sum insured (INR)", "money", "cpm"),
    ManualField("expediting_limit", "Express freight, overtime and holiday wages limit (INR)", "money", "expediting_limit"),
    ManualField("glass_breakage", "Breakage of glass covered (CAR)", "choice", None, _FLAGS),
    ManualField("cross_liability", "Cross liability asked for (EAR)", "choice", None, _FLAGS),
    ManualField("catalyst_value", "Value of catalyst covered during hot testing (EAR, INR)", "money", None),
    ManualField("surrounding_flexa", "Surrounding property includes FLEXA perils", "choice", None, _FLAGS),
    ManualField("reinstatement_percent", "Automatic reinstatement, as % of the sum insured", "decimal", None),
    ManualField("expediting_claim_percent", "Expediting cost limit, as % of the net claim", "decimal", None),
    ManualField("excess_multiple", "Excess opted, as a multiple of the tariff minimum (1 = minimum)", "decimal", None),
    ManualField("site_unprotected", "Site is unprotected against fire (EAR)", "choice", None, _FLAGS),
    ManualField("basic_rate_per_mille", "Basic rate per mille, where the schedule row refers elsewhere", "decimal", None),
)
_BY_NAME = {field.name: field for field in FIELDS}


def clean_manual(form: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """Check a submitted form. Returns the accepted values and the reason for each rejected one."""
    accepted: dict[str, str] = {}
    errors: dict[str, str] = {}
    for field in FIELDS:
        raw = form.get(field.name, "").strip()
        if not raw:
            continue
        value, problem = _clean(field, raw)
        if problem:
            errors[field.name] = problem
        else:
            accepted[field.name] = value
    return accepted, errors


def _clean(field: ManualField, raw: str) -> tuple[str, str | None]:
    if field.kind == "choice":
        token = raw.upper().replace("-", "_").replace(" ", "_")
        if token not in field.choices:
            return "", f"{field.label} must be one of {', '.join(field.choices)}"
        return token, None
    if field.kind == "pincode":
        token = re.sub(r"\s+", "", raw)
        if re.fullmatch(r"[1-9]\d{5}", token) is None:
            return "", "a pincode is six digits"
        return token, None
    if field.kind == "row":
        token = raw.upper()
        if re.fullmatch(r"\d{5,7}[A-Z]?|(?:CAR|EAR)-\d{3}", token) is None:
            return "", "give an item id such as CAR-007 or a printed risk code such as 014043"
        return token, None
    if field.kind == "whole":
        if re.fullmatch(r"\d{1,4}", raw) is None:
            return "", f"{field.label} must be a whole number"
        return str(int(raw)), None
    plain = raw.replace(",", "")
    try:
        number = Decimal(plain)
    except InvalidOperation:
        return "", f"{field.label} must be a number"
    if not number.is_finite() or number < 0:
        return "", f"{field.label} must be a number that is not negative"
    return format(number, "f"), None


def apply_manual(inputs: EvaluationInputs, manual: dict[str, str]) -> None:
    """Put the entered values over the extracted ones and record that a person entered them."""
    for name, value in manual.items():
        field = _BY_NAME.get(name)
        if field is None:
            continue
        _set(inputs, name, value)
        if field.replaces:
            inputs.blocked.pop(field.replaces, None)
        inputs.manual[name] = value


def _set(inputs: EvaluationInputs, name: str, value: str) -> None:
    if name in ("sum_insured", "contract_value", "civil_works_value", "erected_value"):
        setattr(inputs, name, _inr(value))
    elif name == "tariff_risk_code":
        inputs.tariff_risk_code = value
    elif name == "project_months":
        inputs.duration_count, inputs.duration_unit = int(value), "month"
    elif name == "testing_months":
        inputs.testing_count, inputs.testing_unit = int(value), "month"
    elif name == "location_in_india":
        inputs.location_in_india = value == "YES"
    elif name == "earthquake_occupancy":
        inputs.earthquake_occupancy = value
    elif name == "earthquake_cover":
        inputs.earthquake_cover = value == "YES"
    elif name == "earthquake_excess_multiple":
        inputs.earthquake_excess_multiple = Decimal(value)
    elif name == "expediting_limit":
        inputs.expediting_limit = _inr(value)
    elif name == "glass_breakage":
        inputs.glass_breakage = value == "YES"
    elif name == "cross_liability":
        inputs.cross_liability = value == "YES"
    elif name == "catalyst_value":
        inputs.catalyst_value = _inr(value)
    elif name == "surrounding_flexa":
        inputs.surrounding_flexa = value == "YES"
    elif name == "reinstatement_percent":
        inputs.reinstatement_percent = Decimal(value)
    elif name == "expediting_claim_percent":
        inputs.expediting_claim_percent = Decimal(value)
    elif name == "escalation_percent":
        inputs.escalation_percent = Decimal(value)
    elif name == "third_party_limit":
        inputs.requested_tpl = _inr(value)
    elif name == "debris_removal_limit":
        inputs.debris_limit = _inr(value)
    elif name == "surrounding_property_limit":
        inputs.surrounding_limit = _inr(value)
    elif name == "air_freight_indemnity":
        inputs.air_freight_selected, inputs.indemnity_amount = True, _inr(value)
    elif name == "additional_customs_duty":
        inputs.customs_selected, inputs.customs_amount = True, _inr(value)
    elif name == "cpm_sum_insured":
        inputs.cpm_selected, inputs.cpm_sum_insured = True, _inr(value)
    elif name == "excess_multiple":
        multiple = Decimal(value)
        inputs.normal_excess_multiple = multiple
        inputs.companion_excess_multiple = multiple
        inputs.voluntary_excess_multiple = multiple
    elif name == "site_unprotected":
        inputs.site_unprotected = value == "YES"
    elif name == "basic_rate_per_mille":
        inputs.basic_rate_per_mille = Decimal(value)
        inputs.basic_rate_origin = "entered"


def _inr(value: str) -> MoneyAmount:
    return MoneyAmount(Decimal(value), "INR")
