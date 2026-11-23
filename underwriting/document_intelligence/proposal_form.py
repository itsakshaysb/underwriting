"""Read the proposal forms printed in the CAR and EAR tariffs.

A submission usually carries one of these forms, filled in. Each question below is the wording printed in the
tariff, so a table is treated as a proposal form only when several of those questions appear in it. Inside such a
table nothing else is read as a label: 'Customs Duty' inside the landed cost is not the Additional Customs Duty
cover, and only the form's own question for that cover is taken.
"""

import re
from dataclasses import dataclass

from underwriting.document_intelligence.models import Cell

# (question as printed, fields it answers, the tariff form it is printed in)
QUESTIONS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("Name & Address of the Principal", ("principal",), "CAR and EAR"),
    ("Name & Address of the Contractor", ("contractor",), "CAR and EAR"),
    ("Name & Address of the Sub Contractor", ("subcontractors",), "CAR and EAR"),
    ("Whose Interests are to be Insured", ("insured",), "CAR and EAR"),
    ("Full description of the Contract", ("project_description",), "CAR"),
    ("Type of main plant", ("project_type",), "EAR"),
    ("Full description of the plant & Machinery to be erected", ("project_description",), "EAR"),
    ("Location of Contract site", ("project_location",), "CAR"),
    ("Location of site where the Plant is to be erected", ("project_location",), "EAR"),
    ("Flood/Inundation", ("flood_exposure",), "CAR"),
    ("Cover required during maintenance period", ("maintenance_period",), "CAR"),
    ("Period of Insurance required", ("project_duration",), "CAR and EAR"),
    ("Duration of testing period", ("testing_period",), "EAR"),
    ("Contract Price", ("contract_value",), "CAR"),
    ("TOTAL VALUE OF CONSTRUCTION", ("sum_insured",), "CAR"),
    ("Completely Erected value", ("erected_value", "sum_insured"), "EAR"),
    ("Construction Plant", ("cpm",), "CAR and EAR"),
    ("Clearance", ("debris_removal_limit",), "CAR and EAR"),
    ("Insured's own surrounding property", ("surrounding_property_limit",), "CAR and EAR"),
    ("Additional Customs Duty", ("customs_duty",), "EAR"),
    ("Air Freight", ("air_freight",), "EAR"),
    ("Extra charges for Express Freight", ("expediting_limit",), "CAR and EAR"),
    ("Do you wish to cover earthquake", ("earthquake_cover",), "EAR"),
    ("For any one accident", ("third_party_liability",), "CAR and EAR"),
)
MINIMUM_QUESTIONS = 4
_PERIOD_FIELDS = {"project_duration", "maintenance_period", "testing_period"}
_NUMBERING = re.compile(r"^(?:\d+(?:\.\d+)?|[a-z]|[ivx]{1,4})[).]?\s+|^\d+(?:\.\d+)?\s*", re.IGNORECASE)
_MARKER = re.compile(r"^(?:[a-z]\)|[ivx]{1,4}\)|[a-z]\)\s*\([ivx]+\))\.?$", re.IGNORECASE)
_PERIOD = re.compile(r"(\d+)\s*(days?|months?|years?)\b", re.IGNORECASE)
_NOTHING = {"nil", "na", "n/a", "n.a.", "not applicable", "not required", "none", "-", "--"}
_BEFORE_PERIOD = re.compile(r"^(?:[a-z]\))?[\s.…_]*$", re.IGNORECASE)
_AFTER_PERIOD = re.compile(r"^[\s,.;]*(?:(?:from|to|till|upto)\b.*)?$", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True)
class FormAnswer:
    field: str
    text: str
    question: str
    cell: Cell
    printed_in: str


def _letters(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.casefold())


_KNOWN = tuple((_letters(question), question, fields, printed) for question, fields, printed in QUESTIONS)


def _question(text: str) -> tuple[str, tuple[str, ...], str, str] | None:
    """The known question a cell opens with, allowing for the form's own numbering in front of it."""
    stripped = text.strip()
    for _attempt in range(3):
        shorter = _NUMBERING.sub("", stripped, count=1)
        if shorter == stripped:
            break
        stripped = shorter
    opening = _letters(stripped)
    for key, question, fields, printed in _KNOWN:
        if opening.startswith(key):
            return question, fields, printed, stripped
    return None


def question_prefix(text: str) -> bool:
    """True when the text is the start of a known question that has not yet been completed."""
    stripped = text.strip()
    for _attempt in range(3):
        shorter = _NUMBERING.sub("", stripped, count=1)
        if shorter == stripped:
            break
        stripped = shorter
    opening = _letters(stripped)
    if not opening:
        return False
    return any(key.startswith(opening) and key != opening for key, _question, _fields, _printed in _KNOWN)


def opens_question(text: str) -> bool:
    return _question(text) is not None


def _is_blank(text: str) -> bool:
    lowered = text.casefold().strip()
    if lowered in _NOTHING:
        return True
    if re.search(r"\byes\b", lowered) and re.search(r"\bno\b", lowered):
        return True
    rest = re.sub(r"\b(rs|months?|from|to|d)\b", " ", lowered)
    return re.search(r"[a-z0-9]", rest) is None


def _period(text: str) -> str:
    """The stated period, when the answer is a period with nothing but its dates after it.

    '24 months, from 01/04/2027 To 31/03/2029' gives '24 months'. '2 years approx.' is returned whole, so that it
    is flagged for a person and not read as a firm period.
    """
    found = _PERIOD.search(text)
    if found is None:
        return text
    if not _BEFORE_PERIOD.fullmatch(text[: found.start()]) or not _AFTER_PERIOD.fullmatch(text[found.end() :]):
        return text
    return f"{found.group(1)} {found.group(2)}"


def read_form(rows: tuple[tuple[Cell, ...], ...]) -> list[FormAnswer] | None:
    """The answers on a tariff proposal form, or None when the table is not one."""
    located = []
    for row in rows:
        for column, cell in enumerate(row):
            known = _question(cell.text)
            if known is not None:
                located.append((row, column, cell, known))
                break
    if len({known[0] for _row, _column, _cell, known in located}) < MINIMUM_QUESTIONS:
        return None
    answers: list[FormAnswer] = []
    for row, column, cell, (question, fields, printed, stripped) in located:
        pieces = []
        last = None
        for other in row[column + 1 :]:
            text = other.text.strip()
            if not text or text == cell.text.strip() or _MARKER.fullmatch(text):
                continue
            if last is None:
                last = other
            pieces.append(text)
        answer = " ".join(pieces)
        inside = _PERIOD.search(stripped) if fields[0] in _PERIOD_FIELDS else None
        if inside is not None:
            answer = f"{inside.group(0)} {answer}".strip()
            last = last or cell
        if last is None or _is_blank(answer):
            continue
        for name in fields:
            text = _period(answer) if name in _PERIOD_FIELDS else answer
            answers.append(FormAnswer(name, text, question, last, printed))
    return answers
