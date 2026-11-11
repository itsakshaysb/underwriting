"""List the exposures the facts of a case point to. Each one names its fact and the tariff clause it relates to."""

from dataclasses import dataclass

from underwriting.document_intelligence.models import Fact, FieldStatus, StructuredRisk
from underwriting.document_intelligence.values import YesNo, format_value
from underwriting.exposure_engine.zones import ZoneResolution
from underwriting.tariff_engine.decimals import CRORE, text
from underwriting.tariff_engine.models import EvaluationInputs
from underwriting.tariff_engine.schedule import find_item

_TARIFF = {
    "CAR": {
        "earthquake": "CAR General Regulation 11: for Zone I and II the minimum excess for claims from Acts of God perils is Rs 25,000 (Zone I) or Rs 10,000 (Zone II) per claim, or the schedule's column 7 excess if higher",
        "aog": "CAR General Regulation 11: column 7 of the rate schedule gives the minimum excess for collapse claims and claims from Acts of God perils",
        "surrounding": "CAR General Regulation 15: 50% of the CAR rate on the limit fixed for the surrounding property",
        "tpl": "CAR General Regulation 14: up to Rs 1 crore for a sum insured up to Rs 10 crore; above that, 10% of the completely erected value or Rs 10 crore, whichever is lower",
        "escalation": "CAR General Regulation 16: escalation is limited to 50% of the sum insured and is permitted only at inception",
        "cpm": "CAR General Regulation 20: plant and machinery within 5% of the sum insured or Rs 25 lakh, whichever is lower, may be covered under the policy at the Contractor's Plant and Machinery tariff",
        "customs": "CAR General Regulations 18 and 19: air freight at 5% of the indemnity selected; additional customs duty at 2% of the amount selected",
        "large": "CAR Annexure I: norms for projects with a sum insured above Rs 100 crore and up to Rs 1500 crore",
        "out": "CAR Annexure I item 7: projects valued in excess of Rs 1500 crore go out of tariff",
        "earthquake_period": "CAR General Regulation 9: the earthquake rate is pro-rata for a period shorter than one year and is charged for the total CAR period",
        "maintenance": "CAR General Regulation 23: maintenance visits and extended maintenance cover",
    },
    "EAR": {
        "earthquake": "EAR General Regulation 10: the excess for claims from Acts of God perils is 10% of the claim amount, minimum the testing period excess, upper limit Rs 5 crore",
        "aog": "EAR General Regulation 10: the excess for claims from Acts of God perils is 10% of the claim amount, minimum the testing period excess, upper limit Rs 5 crore",
        "surrounding": "EAR General Regulation 18: 50% of the EAR/SCE rate on the limit selected for surrounding property",
        "tpl": "EAR General Regulation 14: up to Rs 1 crore for a sum insured up to Rs 10 crore; above that, 10% of the completely erected value or Rs 10 crore, whichever is lower",
        "escalation": "EAR General Regulation 19: escalation is limited to 50% of the sum insured, expressed in percentage, and permitted only at inception",
        "cpm": "EAR General Regulation 24: plant and machinery within 5% of the sum insured or Rs 25 lakh, whichever is lower, may be covered under the policy at the Contractor's Plant and Machinery tariff",
        "customs": "EAR General Regulations 22 and 23: air freight at 5% of the indemnity selected; additional customs duty at 2% of the amount selected",
        "large": "EAR Annexure I: norms for projects with a sum insured above Rs 100 crore and up to Rs 1500 crore",
        "out": "EAR Annexure I item 7: projects valued in excess of Rs 1500 crore go out of tariff",
        "earthquake_period": "EAR General Regulation 9(f): where the overall period exceeds 12 months the earthquake rate should be reworked",
        "fire": "EAR General Regulation 11: for an unprotected site the excess is 10% of the claim (sum insured below Rs 50 crore) or 20% (Rs 50 crore and above), minimum the testing period excess",
        "testing": "EAR General Regulation 25 C and rate schedule column 7: testing beyond one month is charged per month or part thereof; Regulation 28: the testing period shall not exceed 12 months",
        "maintenance": "EAR General Regulation 26: maintenance cover is granted at inception only",
    },
}


@dataclass(frozen=True)
class Exposure:
    code: str
    title: str
    detail: str
    basis: str
    tariff_reference: str | None

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "title": self.title,
            "detail": self.detail,
            "basis": self.basis,
            "tariff_reference": self.tariff_reference,
        }


def analyse_exposures(
    policy_type: str,
    risk: StructuredRisk,
    inputs: EvaluationInputs,
    zone: ZoneResolution,
) -> tuple[Exposure, ...]:
    clauses = _TARIFF[policy_type]
    found: list[Exposure] = []

    def add(code: str, title: str, detail: str, basis: str, clause: str | None) -> None:
        found.append(Exposure(code, title, detail, basis, clauses.get(clause) if clause else None))

    def origin(manual_name: str, fact: Fact | None) -> str:
        if manual_name in inputs.manual:
            return "entered by the underwriter"
        return _evidence(fact) if fact is not None else "derived from the case inputs"

    if zone.status == "CONFLICT":
        add("EARTHQUAKE_ZONE_CONFLICT", "Earthquake zone is in conflict", zone.detail, "documents and the Eq Zone sheet", "earthquake")
    elif zone.zone is not None:
        add("EARTHQUAKE", f"Earthquake Zone {zone.zone}", zone.detail, zone.origin, "earthquake")
    flood = risk.flood_exposure
    if flood.status is FieldStatus.EXTRACTED and isinstance(flood.value, YesNo) and flood.value.value:
        add("FLOOD", "Flood exposure stated", "the documents state a flood exposure", _evidence(flood), "aog")
    fire = risk.fire_protection
    unprotected = inputs.site_unprotected is True
    no_protection = fire.status is FieldStatus.EXTRACTED and isinstance(fire.value, YesNo) and not fire.value.value
    if policy_type == "EAR" and (unprotected or no_protection):
        detail = "the site is entered as unprotected" if unprotected else "the documents state no fire protection"
        add("FIRE_PROTECTION", "Fire protection of the site", detail, origin("site_unprotected", fire), "fire")
    if policy_type == "EAR" and inputs.testing_count is not None:
        unit = inputs.testing_unit or ""
        add(
            "TESTING",
            "Testing period",
            f"testing period of {inputs.testing_count} {unit}{'' if inputs.testing_count == 1 else 's'}",
            origin("testing_months", risk.testing_period),
            "testing",
        )
    if risk.surrounding_property.status is FieldStatus.EXTRACTED or inputs.surrounding_limit is not None:
        detail = (
            f"limit {text(inputs.surrounding_limit.amount)} {inputs.surrounding_limit.currency}"
            if inputs.surrounding_limit is not None
            else f"stated as: {format_value(risk.surrounding_property.value)}; no limit is given"
        )
        add("SURROUNDING_PROPERTY", "Surrounding property", detail, origin("surrounding_property_limit", risk.surrounding_property), "surrounding")
    if inputs.requested_tpl is not None:
        add(
            "THIRD_PARTY_LIABILITY",
            "Third-party liability",
            f"limit requested {text(inputs.requested_tpl.amount)} {inputs.requested_tpl.currency}",
            origin("third_party_limit", risk.third_party_liability),
            "tpl",
        )
    if inputs.escalation_percent is not None:
        add("ESCALATION", "Escalation", f"{text(inputs.escalation_percent)}% of the sum insured", origin("escalation_percent", risk.escalation_percentage), "escalation")
    if inputs.cpm_selected:
        add("CPM", "Contractor's plant and machinery", "cover is requested", origin("cpm_sum_insured", risk.cpm), "cpm")
    imported = risk.imported_equipment_value
    if imported.status is FieldStatus.EXTRACTED or inputs.customs_selected or inputs.air_freight_selected:
        detail = (
            f"imported equipment value {format_value(imported.value)}"
            if imported.status is FieldStatus.EXTRACTED
            else "air freight or additional customs duty cover is requested"
        )
        add("IMPORTED_EQUIPMENT", "Imported equipment", detail, _evidence(imported) if imported.evidence else "case inputs", "customs")
    if risk.maintenance_period.status is FieldStatus.EXTRACTED:
        add("MAINTENANCE", "Maintenance period", format_value(risk.maintenance_period.value), _evidence(risk.maintenance_period), "maintenance")
    if inputs.sum_insured is not None and inputs.sum_insured.currency == "INR":
        crores = inputs.sum_insured.amount / CRORE
        if crores > 1500:
            add("OUT_OF_TARIFF", "Sum insured above Rs 1500 crore", f"sum insured is Rs {text(crores)} crore", origin("sum_insured", risk.sum_insured), "out")
        elif crores > 100:
            add("LARGE_PROJECT", "Large project", f"sum insured is Rs {text(crores)} crore", origin("sum_insured", risk.sum_insured), "large")
    months = _months(inputs)
    if months is not None and months > 12 and zone.zone is not None:
        add("EARTHQUAKE_PERIOD", "Policy period longer than 12 months", f"policy period of {months} months", origin("project_months", risk.project_duration), "earthquake_period")
    if inputs.tariff_risk_code:
        item, _problem = find_item(policy_type, inputs.tariff_risk_code)
        if item is not None and (item.provisional or item.status != "RATED" or item.notes):
            lines = []
            if item.status != "RATED":
                lines.append(f"the schedule prints no rate on this row: {item.instruction}")
            if item.provisional:
                lines.append("the schedule marks the rate as provisional")
            lines.extend(item.notes)
            add("SCHEDULE_ROW_NOTES", f"Rate schedule row {item.item_id}", " ".join(lines), f"{policy_type} rate schedule, page {item.page}", None)
    return tuple(found)


def _months(inputs: EvaluationInputs) -> int | None:
    if inputs.duration_count is None or inputs.duration_unit is None:
        return None
    unit = inputs.duration_unit.casefold().rstrip("s")
    if unit == "month":
        return inputs.duration_count
    if unit == "year":
        return inputs.duration_count * 12
    return None


def _evidence(fact: Fact) -> str:
    if not fact.evidence:
        return "extracted from the documents"
    first = fact.evidence[0]
    place = f"page {first.page}" if first.page is not None else (f"sheet {first.sheet} cell {first.cell}" if first.sheet else "document text")
    return f"{first.filename}, {place}"
