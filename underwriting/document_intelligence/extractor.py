import re
from dataclasses import dataclass

from underwriting.document_intelligence.evidence_linker import link_evidence
from underwriting.document_intelligence.models import (
    FIELD_LABELS,
    Alternative,
    Cell,
    Fact,
    FieldStatus,
    Location,
    ParseResult,
    StructuredRisk,
    Table,
    not_provided,
)
from underwriting.document_intelligence.proposal_form import read_form
from underwriting.document_intelligence.values import (
    Identifier,
    ScalarOutcome,
    TextValue,
    ScalarParse,
    canonical,
    parse_cover,
    parse_currency,
    parse_date,
    parse_description,
    parse_duration,
    parse_id_list,
    parse_money,
    parse_occupancy,
    parse_percentage,
    parse_pincode,
    parse_risk_code,
    parse_text,
    parse_text_list,
    parse_yes_no,
    parse_zone,
)
from underwriting.models import Document

LABELS = {
    "insured": "insured",
    "name of insured": "insured",
    "principal": "principal",
    "contractor": "contractor",
    "subcontractors": "subcontractors",
    "sub-contractors": "subcontractors",
    "project type": "project_type",
    "tariff risk code": "tariff_risk_code",
    "risk code": "tariff_risk_code",
    "tariff item": "tariff_risk_code",
    "pincode": "pincode",
    "pin code": "pincode",
    "site pincode": "pincode",
    "postal code": "pincode",
    "surrounding property limit": "surrounding_property_limit",
    "surrounding property sum insured": "surrounding_property_limit",
    "debris removal limit": "debris_removal_limit",
    "removal of debris limit": "debris_removal_limit",
    "completely erected value": "erected_value",
    "erected value": "erected_value",
    "project location": "project_location",
    "site location": "project_location",
    "project description": "project_description",
    "contract value": "contract_value",
    "contract price": "contract_value",
    "contract sum": "contract_value",
    "sum insured": "sum_insured",
    "total sum insured": "sum_insured",
    "currency": "currency",
    "project start date": "project_start_date",
    "commencement date": "project_start_date",
    "project end date": "project_end_date",
    "completion date": "project_end_date",
    "project duration": "project_duration",
    "civil works value": "civil_works_value",
    "machinery value": "machinery_value",
    "equipment value": "equipment_value",
    "imported equipment value": "imported_equipment_value",
    "imported equipment": "imported_equipment_value",
    "escalation percentage": "escalation_percentage",
    "escalation": "escalation_percentage",
    "testing period": "testing_period",
    "period of testing": "testing_period",
    "maintenance period": "maintenance_period",
    "defects liability period": "maintenance_period",
    "earthquake zone": "earthquake_zone",
    "seismic zone": "earthquake_zone",
    "eq zone": "earthquake_zone",
    "earthquake occupancy": "earthquake_occupancy",
    "earthquake cover": "earthquake_cover",
    "earthquake cover required": "earthquake_cover",
    "express freight": "expediting_limit",
    "express freight limit": "expediting_limit",
    "nature of occupancy": "earthquake_occupancy",
    "occupancy": "earthquake_occupancy",
    "fire protection": "fire_protection",
    "flood exposure": "flood_exposure",
    "surrounding property": "surrounding_property",
    "third party liability": "third_party_liability",
    "third party liability limit": "third_party_liability",
    "air freight": "air_freight",
    "customs duty": "customs_duty",
    "cpm": "cpm",
    "cpm cover": "cpm",
    "contractors plant and machinery": "cpm",
    "requested covers": "requested_covers",
    "covers requested": "requested_covers",
    "equipment id": "equipment_identifiers",
    "equipment identifier": "equipment_identifiers",
    "equipment identifiers": "equipment_identifiers",
    "serial number": "equipment_identifiers",
    "serial no": "equipment_identifiers",
}

_PARSERS = {
    "insured": parse_text,
    "principal": parse_text,
    "contractor": parse_text,
    "subcontractors": parse_text_list,
    "project_type": parse_text,
    "tariff_risk_code": parse_risk_code,
    "pincode": parse_pincode,
    "surrounding_property_limit": parse_money,
    "debris_removal_limit": parse_money,
    "erected_value": parse_money,
    "project_location": parse_text,
    "project_description": parse_description,
    "contract_value": parse_money,
    "currency": parse_currency,
    "project_start_date": parse_date,
    "project_end_date": parse_date,
    "project_duration": parse_duration,
    "sum_insured": parse_money,
    "civil_works_value": parse_money,
    "machinery_value": parse_money,
    "equipment_value": parse_money,
    "imported_equipment_value": parse_money,
    "escalation_percentage": parse_percentage,
    "testing_period": parse_duration,
    "maintenance_period": parse_duration,
    "earthquake_zone": parse_zone,
    "earthquake_occupancy": parse_occupancy,
    "earthquake_cover": parse_yes_no,
    "expediting_limit": parse_money,
    "fire_protection": parse_yes_no,
    "flood_exposure": parse_yes_no,
    "surrounding_property": parse_text,
    "third_party_liability": parse_money,
    "air_freight": parse_cover,
    "customs_duty": parse_cover,
    "cpm": parse_cover,
    "requested_covers": parse_text_list,
    "equipment_identifiers": parse_id_list,
}
_COLLECTIONS = {"subcontractors", "requested_covers", "equipment_identifiers"}
_HINT = re.compile(r"(.+?)\s*\((inr|usd|eur|gbp)\)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Candidate:
    field: str
    value: object | None
    review: bool
    heuristic_confidence: float | None
    evidence: tuple


def extract_candidates(document: Document, parsed: ParseResult) -> list[Candidate]:
    found: list[Candidate] = []
    for span in parsed.spans:
        found.extend(_from_text(document, span.text, span.location))
    for table in parsed.tables:
        found.extend(_from_table(document, table))
    found.extend(_pincodes_in_locations(found))
    return found


_PINCODE = re.compile(r"(?<!\d)[1-9]\d{5}(?!\d)")


def _pincodes_in_locations(found: list[Candidate]) -> list[Candidate]:
    """A site address that carries exactly one six-digit number gives the pincode, unless one was stated."""
    if any(candidate.field == "pincode" for candidate in found):
        return []
    derived = []
    for candidate in found:
        if candidate.field != "project_location" or not isinstance(candidate.value, TextValue):
            continue
        codes = set(_PINCODE.findall(candidate.value.text))
        if len(codes) == 1:
            derived.append(Candidate("pincode", Identifier(codes.pop()), False, 0.6, candidate.evidence))
    return derived


def _from_form(document: Document, table: Table, answers) -> list[Candidate]:
    found: list[Candidate] = []
    for answer in answers:
        page = re.match(r"page (\d+),", answer.cell.reference)
        location = Location(
            page=int(page.group(1)) if page else None,
            sheet=table.sheet or answer.cell.sheet,
            cell=answer.cell.reference,
            table=table.reference,
            section=f"{answer.printed_in} tariff proposal form: {answer.question}",
        )
        evidence = link_evidence(document, location, f"{answer.question}: {answer.text}")
        hint = "INR" if re.match(r"\s*Rs\b", answer.text, re.IGNORECASE) else None
        parsed = parse_field(answer.field, answer.text, hint)
        if parsed.outcome is ScalarOutcome.BLANK:
            continue
        review = parsed.outcome is ScalarOutcome.NEEDS_REVIEW
        found.append(Candidate(answer.field, parsed.value, review, None if review else 0.8, (evidence,)))
    return found


def assemble_risk(candidates: list[Candidate]) -> StructuredRisk:
    grouped: dict[str, list[Candidate]] = {}
    for candidate in _coalesce(candidates):
        grouped.setdefault(candidate.field, []).append(candidate)
    values = {name: _merge(grouped.get(name, [])) for name, _label in FIELD_LABELS}
    return StructuredRisk(**values)


def parse_field(field: str, text: str, currency_hint: str | None = None) -> ScalarParse:
    parser = _PARSERS[field]
    if parser is parse_money:
        return parse_money(text, currency_hint=currency_hint)
    return parser(text)


def resolve_label(text: str) -> tuple[str, str | None] | None:
    label = re.sub(r"\s+", " ", text).strip().casefold().rstrip(":").strip()
    hint = None
    match = _HINT.fullmatch(label)
    if match is not None:
        label = match.group(1).strip()
        hint = match.group(2).upper()
    field = LABELS.get(label)
    if field is None:
        return None
    return field, hint


def _from_text(document: Document, text: str, location: Location) -> list[Candidate]:
    lines = [line.strip() for line in text.splitlines()]
    if not lines:
        lines = [text.strip()]
    found: list[Candidate] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        split = _split_labelled_line(line)
        if split is None:
            index += 1
            continue
        field, raw, hint = split
        nearby = False
        if raw == "" and index + 1 < len(lines):
            nxt = lines[index + 1]
            if nxt and _split_labelled_line(nxt) is None:
                raw = nxt
                nearby = True
        if raw == "":
            index += 1
            continue
        parsed = parse_field(field, raw, hint)
        if parsed.outcome is ScalarOutcome.BLANK:
            index += 1
            continue
        review = parsed.outcome is ScalarOutcome.NEEDS_REVIEW
        excerpt = f"{line} {raw}" if nearby else line
        confidence = None if review else (0.66 if nearby else 0.84)
        evidence = link_evidence(document, location, excerpt)
        found.append(Candidate(field, parsed.value, review, confidence, (evidence,)))
        index += 2 if nearby else 1
    return found


def _from_table(document: Document, table: Table) -> list[Candidate]:
    form = read_form(table.rows)
    if form is not None:
        return _from_form(document, table, form)
    found: list[Candidate] = []
    consumed: set[tuple[int, int]] = set()
    header_index = 0
    while header_index < len(table.rows):
        header = table.rows[header_index]
        mapping = []
        vertical = False
        for column, cell in enumerate(header):
            resolved = resolve_label(cell.text)
            if resolved is None:
                continue
            field, hint = resolved
            right = header[column + 1] if column + 1 < len(header) else None
            if right is not None and right.text.strip() and _parses(field, right.text, hint):
                vertical = True
                break
            mapping.append((column, field, hint, cell))
        if vertical or not mapping:
            header_index += 1
            continue
        drafts: list[Candidate] = []
        data_index = header_index + 1
        while data_index < len(table.rows):
            row = table.rows[data_index]
            if _is_vertical_pair(row):
                break
            for column, field, hint, _header_cell in mapping:
                if column >= len(row):
                    continue
                value_cell = row[column]
                if not value_cell.text.strip():
                    continue
                drafts.extend(
                    _table_value(document, table, field, hint, value_cell, header_confidence=0.8)
                )
            data_index += 1
        if drafts:
            found.extend(drafts)
            for column, _field, _hint, _cell in mapping:
                consumed.add((header_index, column))
            for row_index in range(header_index + 1, data_index):
                for column, _field, _hint, _cell in mapping:
                    consumed.add((row_index, column))
            header_index = data_index
            continue
        header_index += 1
    for row_index, row in enumerate(table.rows):
        if len(row) < 2 or (row_index, 0) in consumed or (row_index, 1) in consumed:
            continue
        resolved = resolve_label(row[0].text)
        if resolved is None or not row[1].text.strip():
            continue
        field, hint = resolved
        found.extend(_table_value(document, table, field, hint, row[1], header_confidence=0.8))
    return found


def _table_value(
    document: Document,
    table: Table,
    field: str,
    hint: str | None,
    value_cell: Cell,
    header_confidence: float,
) -> list[Candidate]:
    location = Location(
        sheet=table.sheet or value_cell.sheet,
        cell=value_cell.reference,
        table=table.reference,
        section=table.section,
    )
    excerpt = value_cell.text
    if value_cell.text.startswith("="):
        evidence = link_evidence(document, location, excerpt)
        return [Candidate(field, None, True, None, (evidence,))]
    parsed = parse_field(field, value_cell.text, hint)
    if parsed.outcome is ScalarOutcome.BLANK:
        return []
    review = parsed.outcome is ScalarOutcome.NEEDS_REVIEW
    evidence = link_evidence(document, location, excerpt)
    confidence = None if review else header_confidence
    return [Candidate(field, parsed.value, review, confidence, (evidence,))]


def _split_labelled_line(line: str) -> tuple[str, str, str | None] | None:
    if ":" not in line:
        return None
    left, right = line.split(":", 1)
    resolved = resolve_label(left)
    if resolved is None:
        return None
    field, hint = resolved
    return field, right.strip(), hint


def _parses(field: str, text: str, hint: str | None) -> bool:
    parsed = parse_field(field, text, hint)
    return parsed.outcome is ScalarOutcome.EXTRACTED


def _is_vertical_pair(row: tuple[Cell, ...]) -> bool:
    if len(row) < 2 or not row[1].text.strip():
        return False
    resolved = resolve_label(row[0].text)
    if resolved is None:
        return False
    field, hint = resolved
    return _parses(field, row[1].text, hint)


def _coalesce(candidates: list[Candidate]) -> list[Candidate]:
    scalar = [item for item in candidates if item.field not in _COLLECTIONS]
    grouped: dict[tuple[str, str], list[Candidate]] = {}
    for item in candidates:
        if item.field not in _COLLECTIONS or not item.evidence:
            continue
        grouped.setdefault((item.field, item.evidence[0].document_id), []).append(item)
    combined: list[Candidate] = []
    for (field, _document_id), items in grouped.items():
        values = []
        review = False
        evidence = []
        confidence = []
        for item in items:
            evidence.extend(item.evidence)
            if item.review or item.value is None:
                review = True
                continue
            pieces = item.value if isinstance(item.value, tuple) else (item.value,)
            for piece in pieces:
                if piece not in values:
                    values.append(piece)
            if item.heuristic_confidence is not None:
                confidence.append(item.heuristic_confidence)
        if not values:
            combined.append(Candidate(field, None, True, None, _dedup(evidence)))
            continue
        combined.append(
            Candidate(
                field,
                tuple(values),
                review,
                None if review or not confidence else min(confidence),
                _dedup(evidence),
            )
        )
    return scalar + combined


def _merge(candidates: list[Candidate]) -> Fact:
    if not candidates:
        return not_provided()
    groups: dict[object, list[Candidate]] = {}
    order: list[object] = []
    bare: list[Candidate] = []
    for candidate in candidates:
        if candidate.value is None:
            bare.append(candidate)
            continue
        key = canonical(candidate.value)
        if key not in groups:
            order.append(key)
            groups[key] = []
        groups[key].append(candidate)
    evidence = _dedup([item for candidate in candidates for item in candidate.evidence])
    if len(groups) > 1:
        alternatives = tuple(
            Alternative(groups[key][0].value, _dedup([item for candidate in groups[key] for item in candidate.evidence]))
            for key in order
        )
        return Fact(None, FieldStatus.CONFLICT, None, evidence, alternatives)
    if len(groups) == 1:
        group = groups[order[0]]
        group_evidence = _dedup(
            [item for candidate in group for item in candidate.evidence]
            + [item for candidate in bare for item in candidate.evidence]
        )
        if bare or any(candidate.review for candidate in group):
            alternative = Alternative(
                group[0].value,
                _dedup([item for candidate in group for item in candidate.evidence]),
            )
            return Fact(None, FieldStatus.NEEDS_REVIEW, None, group_evidence, (alternative,))
        confidence_values = [
            candidate.heuristic_confidence
            for candidate in group
            if candidate.heuristic_confidence is not None
        ]
        confidence = min(confidence_values) if confidence_values else None
        return Fact(group[0].value, FieldStatus.EXTRACTED, confidence, group_evidence, ())
    return Fact(None, FieldStatus.NEEDS_REVIEW, None, evidence, ())


def _dedup(evidence: list) -> tuple:
    unique = []
    for item in evidence:
        if item not in unique:
            unique.append(item)
    return tuple(unique)
