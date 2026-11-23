from dataclasses import dataclass
from enum import Enum


class ParseStatus(Enum):
    PARSED = "PARSED"
    EMPTY = "EMPTY"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"
    UNSUPPORTED = "UNSUPPORTED"


class FieldStatus(Enum):
    EXTRACTED = "EXTRACTED"
    NOT_PROVIDED = "NOT_PROVIDED"
    UNKNOWN = "UNKNOWN"
    CONFLICT = "CONFLICT"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"


class ClassificationStatus(Enum):
    CLASSIFIED = "CLASSIFIED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class Location:
    page: int | None = None
    sheet: str | None = None
    cell: str | None = None
    paragraph: int | None = None
    table: str | None = None
    section: str | None = None


@dataclass(frozen=True)
class TextSpan:
    text: str
    location: Location


@dataclass(frozen=True)
class Cell:
    text: str
    reference: str
    sheet: str | None


@dataclass(frozen=True)
class Table:
    reference: str
    sheet: str | None
    rows: tuple[tuple[Cell, ...], ...]
    section: str | None = None


@dataclass(frozen=True)
class PageText:
    page: int
    text: str
    text_missing: bool


@dataclass(frozen=True)
class ParseResult:
    status: ParseStatus
    message: str | None
    spans: tuple[TextSpan, ...]
    pages: tuple[PageText, ...]
    tables: tuple[Table, ...]
    sheets: tuple[str, ...]


@dataclass(frozen=True)
class Evidence:
    document_id: str
    filename: str
    document_type: str
    page: int | None = None
    sheet: str | None = None
    cell: str | None = None
    paragraph: int | None = None
    table: str | None = None
    section: str | None = None
    excerpt: str = ""


@dataclass(frozen=True)
class Alternative:
    value: object
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True)
class Fact:
    value: object | None
    status: FieldStatus
    heuristic_confidence: float | None
    evidence: tuple[Evidence, ...]
    alternatives: tuple[Alternative, ...] = ()


def not_provided() -> Fact:
    return Fact(None, FieldStatus.NOT_PROVIDED, None, ())


@dataclass(frozen=True)
class Classification:
    manual_type: str
    classified_type: str
    status: ClassificationStatus
    heuristic_confidence: float | None
    discrepancy: bool


@dataclass(frozen=True)
class DocumentIntelligence:
    document_id: str
    filename: str
    manual_type: str
    parse_status: ParseStatus
    message: str | None
    classification: Classification
    pages: tuple[PageText, ...]
    sheets: tuple[str, ...]
    tables_found: int


FIELD_LABELS = (
    ("insured", "Insured"),
    ("principal", "Principal"),
    ("contractor", "Contractor"),
    ("subcontractors", "Subcontractors"),
    ("project_type", "Project type"),
    ("tariff_risk_code", "Tariff risk code"),
    ("project_location", "Project location"),
    ("pincode", "Pincode"),
    ("project_description", "Project description"),
    ("contract_value", "Contract value"),
    ("currency", "Currency"),
    ("project_start_date", "Project start date"),
    ("project_end_date", "Project end date"),
    ("project_duration", "Project duration"),
    ("sum_insured", "Sum insured"),
    ("civil_works_value", "Civil works value"),
    ("machinery_value", "Machinery value"),
    ("equipment_value", "Equipment value"),
    ("imported_equipment_value", "Imported equipment value"),
    ("escalation_percentage", "Escalation percentage"),
    ("testing_period", "Testing period"),
    ("maintenance_period", "Maintenance period"),
    ("earthquake_zone", "Earthquake zone"),
    ("earthquake_occupancy", "Earthquake occupancy"),
    ("earthquake_cover", "Earthquake cover"),
    ("fire_protection", "Fire protection"),
    ("flood_exposure", "Flood exposure"),
    ("surrounding_property", "Surrounding property"),
    ("surrounding_property_limit", "Surrounding property limit"),
    ("debris_removal_limit", "Debris removal limit"),
    ("erected_value", "Completely erected value"),
    ("third_party_liability", "Third party liability"),
    ("air_freight", "Air freight"),
    ("expediting_limit", "Express freight and overtime limit"),
    ("customs_duty", "Customs duty"),
    ("cpm", "CPM"),
    ("requested_covers", "Requested covers"),
    ("equipment_identifiers", "Equipment identifiers"),
)


@dataclass
class StructuredRisk:
    insured: Fact
    principal: Fact
    contractor: Fact
    subcontractors: Fact
    project_type: Fact
    tariff_risk_code: Fact
    project_location: Fact
    pincode: Fact
    project_description: Fact
    contract_value: Fact
    currency: Fact
    project_start_date: Fact
    project_end_date: Fact
    project_duration: Fact
    sum_insured: Fact
    civil_works_value: Fact
    machinery_value: Fact
    equipment_value: Fact
    imported_equipment_value: Fact
    escalation_percentage: Fact
    testing_period: Fact
    maintenance_period: Fact
    earthquake_zone: Fact
    earthquake_occupancy: Fact
    earthquake_cover: Fact
    fire_protection: Fact
    flood_exposure: Fact
    surrounding_property: Fact
    surrounding_property_limit: Fact
    debris_removal_limit: Fact
    erected_value: Fact
    third_party_liability: Fact
    air_freight: Fact
    expediting_limit: Fact
    customs_duty: Fact
    cpm: Fact
    requested_covers: Fact
    equipment_identifiers: Fact

    def named_fields(self) -> tuple[tuple[str, str, Fact], ...]:
        return tuple((name, label, getattr(self, name)) for name, label in FIELD_LABELS)


@dataclass(frozen=True)
class CaseAnalysis:
    case_id: str
    policy_type: str
    documents: tuple[DocumentIntelligence, ...]
    risk: StructuredRisk


def failed_parse(message: str) -> ParseResult:
    return ParseResult(ParseStatus.EXTRACTION_FAILED, message, (), (), (), ())


def unsupported_parse(message: str) -> ParseResult:
    return ParseResult(ParseStatus.UNSUPPORTED, message, (), (), (), ())
