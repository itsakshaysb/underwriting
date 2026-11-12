"""Optional: a language model points to values written in running prose, which the rule-based reader cannot take.

It is off unless UNDERWRITING_LLM_EXTRACTION=anthropic is set, because it sends the text of the case's documents
to the API. Contact details, and the party names the rule-based reader already found, are replaced with
placeholders first; a name it has not found cannot be masked. What comes back is a proposal and never a fact:

- the quote must appear in the document, and the value must appear inside the quote, or the item is discarded;
- the value is turned into a number, period, or code by the same parsers the rule-based reader uses, not by the model;
- a proposal is shown apart from the facts and is used only after a person accepts it, as an entered value.
"""

import json
import re
from dataclasses import dataclass
from typing import Protocol

from underwriting.agents.claude_client import ask, switched_on
from underwriting.document_intelligence.extractor import parse_field
from underwriting.document_intelligence.models import CaseAnalysis, FieldStatus, ParseResult, ParseStatus
from underwriting.privacy.masking import Masker, MaskingFailed, party_names
from underwriting.document_intelligence.values import (
    Duration,
    EarthquakeZone,
    Identifier,
    Money,
    Occupancy,
    Percentage,
    ScalarOutcome,
    format_value,
)

# The fields a model is asked about, with what each means.
FIELDS: dict[str, str] = {
    "insured": "the party to be insured",
    "principal": "the principal or owner of the project",
    "contractor": "the contractor",
    "project_description": "what is being built or erected",
    "project_location": "the address or place of the site",
    "pincode": "the six-digit PIN code of the site",
    "sum_insured": "the sum insured, as an amount of money",
    "contract_value": "the contract price or contract value, as an amount of money",
    "civil_works_value": "the value of the civil works, as an amount of money",
    "erected_value": "the completely erected value, as an amount of money",
    "project_duration": "the policy or project period, as a number of months or years",
    "testing_period": "the testing period, as a number of days or months",
    "maintenance_period": "the maintenance or defects liability period",
    "earthquake_zone": "the earthquake zone, such as Zone II",
    "earthquake_occupancy": "whether the occupancy is industrial or non-industrial",
    "escalation_percentage": "the escalation asked for, as a percentage",
    "third_party_liability": "the third-party liability limit, as an amount of money",
    "debris_removal_limit": "the debris removal limit, as an amount of money",
    "surrounding_property_limit": "the surrounding property limit, as an amount of money",
}
_SYSTEM = """You are helping an insurance underwriter read a submission document for Contractor's All Risks or Erection All Risks insurance.

A rule-based reader has already taken what it can from forms and labelled lines. It cannot read a value written inside a sentence, so some fields are still empty. Your part is to point to where the document states those values.

The user message lists the fields that are still empty and then gives the document text.

For each field the document states, return the exact words that give the value and the sentence or line they sit in. Copy both character for character from the document. Software checks that the quote appears in the document and that the value appears inside the quote, and it discards anything that does not match. The software, not you, turns the words into a number or a period, so give the value as written, for example "Rs. 96 Crores" or "16 months", without converting or tidying it.

Report only what the document says. Leave out a field the document does not state. If the document gives two different values for one field, report both. Do not work a value out from other values, and do not bring in anything from outside the document.

Reply with a JSON array and nothing else. Each item has three keys: "field" (one of the field names listed), "value" (the words that state the value), and "quote" (the sentence or line that contains them, no longer than 300 characters). Reply [] if the document states none of the fields."""
_MAX_QUOTE = 300
_MAX_TEXT = 100_000


@dataclass(frozen=True)
class Proposal:
    field: str
    label: str
    shown: str
    quote: str
    document_id: str
    filename: str
    page: int | None
    manual_field: str | None
    manual_value: str | None

    def as_dict(self) -> dict:
        return {
            "field": self.field,
            "label": self.label,
            "value": self.shown,
            "quote": self.quote,
            "document": self.filename,
            "page": self.page,
            "can_be_accepted_as": self.manual_field,
        }


@dataclass(frozen=True)
class ProposalSet:
    status: str
    proposals: tuple[Proposal, ...]
    discarded: int
    note: str

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "proposals": [item.as_dict() for item in self.proposals],
            "discarded": self.discarded,
            "note": self.note,
        }


class ProseReader(Protocol):
    def read(self, wanted: dict[str, str], document_text: str) -> tuple[str, list]:
        """Returns a status and the raw items: dictionaries with field, value, and quote."""
        ...


class NoProseReader:
    def read(self, wanted: dict[str, str], document_text: str) -> tuple[str, list]:
        return "DISABLED", []


class ClaudeProseReader:
    def __init__(self, client=None) -> None:
        self._client = client

    def read(self, wanted: dict[str, str], document_text: str) -> tuple[str, list]:
        listing = "\n".join(f"- {name}: {meaning}" for name, meaning in wanted.items())
        reply = ask(_SYSTEM, f"Fields still empty:\n{listing}\n\nDocument text:\n{document_text}", self._client)
        if reply.status != "OK" or reply.text is None:
            return reply.status, []
        start, end = reply.text.find("["), reply.text.rfind("]")
        if start < 0 or end <= start:
            return "FAILED", []
        try:
            items = json.loads(reply.text[start : end + 1])
        except json.JSONDecodeError:
            return "FAILED", []
        return "OK", items if isinstance(items, list) else []


def configured_prose_reader() -> ProseReader:
    if switched_on("UNDERWRITING_LLM_EXTRACTION"):
        return ClaudeProseReader()
    return NoProseReader()


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def _manual(field: str, value: object) -> tuple[str | None, str | None]:
    """The underwriter input a proposed value would fill, when it has one and the value suits it."""
    if isinstance(value, Money):
        names = {
            "sum_insured": "sum_insured",
            "contract_value": "contract_value",
            "civil_works_value": "civil_works_value",
            "erected_value": "erected_value",
            "third_party_liability": "third_party_limit",
            "debris_removal_limit": "debris_removal_limit",
            "surrounding_property_limit": "surrounding_property_limit",
        }
        if field in names and value.currency == "INR":
            return names[field], format(value.amount, "f")
        return None, None
    if isinstance(value, Duration) and field in ("project_duration", "testing_period"):
        name = "project_months" if field == "project_duration" else "testing_months"
        if value.unit == "month":
            return name, str(value.count)
        if value.unit == "year":
            return name, str(value.count * 12)
        return None, None
    if isinstance(value, Identifier) and field == "pincode":
        return "pincode", value.code
    if isinstance(value, EarthquakeZone) and field == "earthquake_zone":
        from underwriting.exposure_engine.zones import normal_zone

        zone = normal_zone(value.code)
        return ("earthquake_zone", zone) if zone in ("I", "II", "III", "IV") else (None, None)
    if isinstance(value, Occupancy) and field == "earthquake_occupancy":
        return "earthquake_occupancy", value.code
    if isinstance(value, Percentage) and field == "escalation_percentage":
        return "escalation_percent", format(value.points, "f")
    return None, None


def check_items(
    items: list,
    wanted: dict[str, str],
    document_id: str,
    filename: str,
    parsed: ParseResult,
    labels: dict[str, str],
) -> tuple[list[Proposal], int]:
    """Keep only the items whose quote is in the document, whose value is in the quote, and whose value parses."""
    whole = _flat("\n".join(span.text for span in parsed.spans))
    pages = [(page.page, _flat(page.text)) for page in parsed.pages]
    kept: list[Proposal] = []
    discarded = 0
    for item in items:
        if not isinstance(item, dict):
            discarded += 1
            continue
        field, value_text, quote = item.get("field"), item.get("value"), item.get("quote")
        if field not in wanted or not isinstance(value_text, str) or not isinstance(quote, str):
            discarded += 1
            continue
        flat_quote, flat_value = _flat(quote), _flat(value_text)
        if not flat_quote or not flat_value or len(quote) > _MAX_QUOTE:
            discarded += 1
            continue
        if flat_quote not in whole or flat_value not in flat_quote:
            discarded += 1
            continue
        hint = "INR" if re.match(r"\s*(rs\b|₹|inr\b)", value_text, re.IGNORECASE) else None
        result = parse_field(field, value_text, hint)
        if result.outcome is not ScalarOutcome.EXTRACTED or result.value is None:
            discarded += 1
            continue
        page = next((number for number, text in pages if flat_quote in text), None)
        manual_field, manual_value = _manual(field, result.value)
        proposal = Proposal(
            field=field,
            label=labels.get(field, field),
            shown=format_value(result.value),
            quote=" ".join(quote.split()),
            document_id=document_id,
            filename=filename,
            page=page,
            manual_field=manual_field,
            manual_value=manual_value,
        )
        if proposal not in kept:
            kept.append(proposal)
    return kept, discarded


def propose(case, analysis: CaseAnalysis, parsed_documents: list[tuple[object, ParseResult]], reader: ProseReader) -> ProposalSet:
    """Ask the reader about each readable document, for the fields the rule-based reader left empty."""
    if isinstance(reader, NoProseReader) or analysis is None:
        return ProposalSet("DISABLED", (), 0, "Language-model reading of prose is switched off.")
    labels = {name: label for name, label, _fact in analysis.risk.named_fields()}
    wanted = {
        name: meaning
        for name, meaning in FIELDS.items()
        if getattr(analysis.risk, name).status in (FieldStatus.NOT_PROVIDED, FieldStatus.NEEDS_REVIEW)
    }
    if not wanted:
        return ProposalSet("NOT_NEEDED", (), 0, "The rule-based reader left none of these fields empty.")
    kept: list[Proposal] = []
    discarded = 0
    failures = 0
    known = [
        format_value(getattr(analysis.risk, name).value)
        for name in ("insured", "principal", "contractor", "subcontractors")
        if getattr(analysis.risk, name).status is FieldStatus.EXTRACTED and getattr(analysis.risk, name).value is not None
    ]
    masker = Masker(party_names(known))
    for document, parsed in parsed_documents:
        if parsed.status is not ParseStatus.PARSED:
            continue
        text = "\n".join(span.text for span in parsed.spans)[:_MAX_TEXT]
        try:
            masked = masker.mask_or_fail(text)
        except MaskingFailed:
            failures += 1
            continue
        status, items = reader.read(wanted, masked)
        if status != "OK":
            failures += 1
            continue
        items = [
            {**item, "value": masker.unmask(item["value"]), "quote": masker.unmask(item["quote"])}
            if isinstance(item, dict) and isinstance(item.get("value"), str) and isinstance(item.get("quote"), str)
            else item
            for item in items
        ]
        found, dropped = check_items(items, wanted, document.document_id, document.filename, parsed, labels)
        kept.extend(found)
        discarded += dropped
    note = (
        "Proposed by a language model. Each quote was found in the document and each value inside its quote. "
        "A proposal is not a fact and is used only if a person accepts it."
    )
    if failures:
        note += f" {failures} document(s) could not be read by the model."
    status = "FAILED" if failures and not kept else "PROPOSED"
    return ProposalSet(status, tuple(kept), discarded, note)
