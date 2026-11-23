import re

from underwriting.document_intelligence.models import Fact, FieldStatus, StructuredRisk
from underwriting.document_intelligence.values import CoverFlag, Duration, EarthquakeZone, Identifier, Money, Occupancy, Percentage, YesNo
from underwriting.tariff_engine.models import EvaluationInputs, MoneyAmount

_ZONES = {"I": "I", "II": "II", "III": "III", "IV": "IV", "1": "I", "2": "II", "3": "III", "4": "IV"}


def inputs_from_risk(risk: StructuredRisk) -> EvaluationInputs:
    inputs = EvaluationInputs()
    inputs.sum_insured = _money(risk.sum_insured, "sum_insured", inputs)
    inputs.contract_value = _money(risk.contract_value, "contract_value", inputs)
    inputs.civil_works_value = _money(risk.civil_works_value, "civil_works_value", inputs)
    inputs.requested_tpl = _money(risk.third_party_liability, "third_party_liability", inputs)
    inputs.erected_value = _money(risk.erected_value, "erected_value", inputs)
    inputs.surrounding_limit = _money(risk.surrounding_property_limit, "surrounding_property_limit", inputs)
    inputs.debris_limit = _money(risk.debris_removal_limit, "debris_removal_limit", inputs)
    inputs.tariff_risk_code = _identifier(risk.tariff_risk_code, "tariff_risk_code", inputs)
    inputs.testing_count, inputs.testing_unit = _duration(risk.testing_period, "testing_period", inputs)
    inputs.escalation_percent = _percent(risk.escalation_percentage, "escalation_percentage", inputs)
    count, unit = _duration(risk.project_duration, "project_duration", inputs)
    inputs.duration_count = count
    inputs.duration_unit = unit
    inputs.earthquake_zone = _zone(risk.earthquake_zone, inputs)
    inputs.earthquake_occupancy = _occupancy(risk.earthquake_occupancy, inputs)
    inputs.earthquake_cover = _flag(risk.earthquake_cover, "earthquake_cover", inputs)
    inputs.expediting_limit = _money(risk.expediting_limit, "expediting_limit", inputs)
    inputs.air_freight_selected, inputs.indemnity_amount = _cover(risk.air_freight, "air_freight", inputs)
    inputs.customs_selected, inputs.customs_amount = _cover(risk.customs_duty, "customs_duty", inputs)
    inputs.cpm_selected, inputs.cpm_sum_insured = _cover(risk.cpm, "cpm", inputs)
    return inputs


def _money(fact: Fact, name: str, inputs: EvaluationInputs) -> MoneyAmount | None:
    if fact.status is FieldStatus.NOT_PROVIDED:
        return None
    if fact.status is not FieldStatus.EXTRACTED or not isinstance(fact.value, Money):
        inputs.blocked[name] = fact.status.value
        return None
    if not fact.value.currency:
        inputs.blocked[name] = "currency not stated"
        return None
    return MoneyAmount(fact.value.amount, fact.value.currency)


def _percent(fact: Fact, name: str, inputs: EvaluationInputs) -> object:
    if fact.status is FieldStatus.NOT_PROVIDED:
        return None
    if fact.status is not FieldStatus.EXTRACTED or not isinstance(fact.value, Percentage):
        inputs.blocked[name] = fact.status.value
        return None
    return fact.value.points


def _duration(fact: Fact, name: str, inputs: EvaluationInputs) -> tuple[int | None, str | None]:
    if fact.status is FieldStatus.NOT_PROVIDED:
        return None, None
    if fact.status is not FieldStatus.EXTRACTED or not isinstance(fact.value, Duration):
        inputs.blocked[name] = fact.status.value
        return None, None
    return fact.value.count, fact.value.unit


def _zone(fact: Fact, inputs: EvaluationInputs) -> str | None:
    if fact.status is FieldStatus.NOT_PROVIDED:
        return None
    if fact.status is not FieldStatus.EXTRACTED or not isinstance(fact.value, EarthquakeZone):
        inputs.blocked["earthquake_zone"] = fact.status.value
        return None
    token = re.sub(r"^ZONE\s+", "", fact.value.code.strip().upper())
    return _ZONES.get(token, token)


def _flag(fact: Fact, name: str, inputs: EvaluationInputs) -> bool | None:
    if fact.status is FieldStatus.NOT_PROVIDED:
        return None
    if fact.status is not FieldStatus.EXTRACTED or not isinstance(fact.value, YesNo):
        inputs.blocked[name] = fact.status.value
        return None
    return fact.value.value


def _identifier(fact: Fact, name: str, inputs: EvaluationInputs) -> str | None:
    if fact.status is FieldStatus.NOT_PROVIDED:
        return None
    if fact.status is not FieldStatus.EXTRACTED or not isinstance(fact.value, Identifier):
        inputs.blocked[name] = fact.status.value
        return None
    return fact.value.code


def _occupancy(fact: Fact, inputs: EvaluationInputs) -> str | None:
    if fact.status is FieldStatus.NOT_PROVIDED:
        return None
    if fact.status is not FieldStatus.EXTRACTED or not isinstance(fact.value, Occupancy):
        inputs.blocked["earthquake_occupancy"] = fact.status.value
        return None
    return fact.value.code


def _cover(fact: Fact, name: str, inputs: EvaluationInputs) -> tuple[bool | None, MoneyAmount | None]:
    if fact.status is FieldStatus.NOT_PROVIDED:
        return None, None
    if fact.status is not FieldStatus.EXTRACTED or not isinstance(fact.value, CoverFlag):
        inputs.blocked[name] = fact.status.value
        return None, None
    if not fact.value.included:
        return False, None
    if fact.value.amount is None or not fact.value.amount.currency:
        inputs.blocked[name] = "amount not stated"
        return True, None
    return True, MoneyAmount(fact.value.amount.amount, fact.value.amount.currency)
