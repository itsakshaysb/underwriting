"""Optional council of language-model analysts that comment on a finished underwriting summary.

Three roles, each with one job:

- the engineering analyst reads the inspection and engineering reports on the case;
- the guidelines and treaty analyst sets the case against the company clauses that retrieval found;
- the chair draws their findings and the rule-based results into one note.

It is off unless UNDERWRITING_LLM_COUNCIL=anthropic is set. Before anything is sent, party names and contact
details are replaced with placeholders, and nothing is sent if a known name survives. What comes back is checked:

- an engineering finding is kept only if it quotes words that are in the report it was given;
- a guidelines finding is kept only if it cites a clause it was given;
- a finding or note that states a figure not present in its input is dropped or flagged.

The council cannot change a fact, a rate, a premium, a referral reason, or a status, and it does not decide.
"""

import json
import re
from dataclasses import dataclass
from typing import Callable

from underwriting.agents.claude_client import Reply, ask, switched_on
from underwriting.agents.commentary import build_brief
from underwriting.document_intelligence.models import CaseAnalysis, FieldStatus, ParseResult, ParseStatus
from underwriting.document_intelligence.values import format_value
from underwriting.privacy.masking import Masker, MaskingFailed, party_names

Asker = Callable[[str, str], Reply]
_PARTY_FIELDS = ("insured", "principal", "contractor", "subcontractors")
_ENGINEERING_TYPES = ("RISK_INSPECTION", "ENGINEERING_REPORT")
_DOCUMENT_LIMIT = 30_000
_CLAUSE_LIMIT = 1_500
_COMMON = """You are one member of a small council that supports an insurance underwriter working on Contractor's All Risks and Erection All Risks business in India.

The case has already been through a rule-based workflow. Every fact, rate, premium, limit, and referral reason in the material you are given was extracted from documents or calculated by code. Those are settled, and you are not being asked to check or change them. Names of people and companies have been replaced with placeholders such as [PARTY_1]; use the placeholders as they are.

The underwriter makes the decision. Do not recommend accepting or declining the risk, and do not state or estimate any rate, premium, excess, or limit that is not in the material. If the material gives you too little to say something useful, return fewer findings; an empty list is a good answer when nothing is there."""
_ENGINEERING = _COMMON + """

Your job is the engineering view. You are given the case details and the text of the inspection and engineering reports on the case. Read the reports for what bears on the physical risk: ground and foundation conditions, exposure to flood or other natural perils, fire protection, the method and sequence of work, testing and commissioning, the state of second-hand plant, nearby property, and anything the report's author flags as a concern.

Software will check your work against the reports. For each finding, copy one or more short passages from a report, character for character, that the finding rests on. A finding whose quotes cannot be found in the reports is discarded, so do not paraphrase inside a quote.

Reply with a JSON object and nothing else:
{"findings": [{"topic": "a few words", "finding": "one or two sentences in plain language", "quotes": ["exact words from a report"]}], "questions": ["a question the underwriter could put to the broker or the insured"]}"""
_GUIDELINES = _COMMON + """

Your job is the company's own guidelines, authority matrix, and reinsurance treaty. You are given the case details and the clauses that a search found for this case, each with an id. Set the case against those clauses: which clause bears on which feature of the case, what it asks for that the case does not yet show, and where two clauses pull in different directions.

Software will check your work against the clauses. Each finding must name the id of every clause it rests on. A finding that cites no clause you were given is discarded. Work only from the clauses supplied; if you know of a rule that is not among them, leave it out.

Reply with a JSON object and nothing else:
{"findings": [{"topic": "a few words", "finding": "one or two sentences in plain language", "clauses": ["clause id"]}], "questions": ["a question the underwriter could put to the broker, the insured, or a colleague"]}"""
_CHAIR = _COMMON + """

Your job is to chair. You are given the case details with the rule-based results, and the findings of the engineering analyst and the guidelines and treaty analyst that passed their checks. Draw them into one short note for the underwriter: what the case is, what stands out, where the analysts and the rule-based results point the same way, where they pull apart, and what is still open. Add no new fact. Every figure you mention must be one that appears in the material.

Reply with a JSON object and nothing else:
{"summary": "one short paragraph", "agreements": ["a point the sources agree on"], "tensions": ["a point where they differ or where something is unresolved"], "questions": ["the questions most worth asking next"]}"""


@dataclass(frozen=True)
class Finding:
    topic: str
    text: str
    basis: tuple[str, ...]

    def as_dict(self) -> dict:
        return {"topic": self.topic, "finding": self.text, "basis": list(self.basis)}


@dataclass(frozen=True)
class AgentReport:
    role: str
    title: str
    status: str
    findings: tuple[Finding, ...] = ()
    questions: tuple[str, ...] = ()
    dropped: int = 0
    model: str | None = None
    note: str = ""

    def as_dict(self) -> dict:
        return {
            "role": self.role,
            "title": self.title,
            "status": self.status,
            "findings": [finding.as_dict() for finding in self.findings],
            "questions": list(self.questions),
            "dropped": self.dropped,
            "model": self.model,
            "note": self.note,
        }


@dataclass(frozen=True)
class ChairNote:
    status: str
    summary: str = ""
    agreements: tuple[str, ...] = ()
    tensions: tuple[str, ...] = ()
    questions: tuple[str, ...] = ()
    unsupported_figures: tuple[str, ...] = ()
    model: str | None = None
    note: str = ""

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "summary": self.summary,
            "agreements": list(self.agreements),
            "tensions": list(self.tensions),
            "questions": list(self.questions),
            "unsupported_figures": list(self.unsupported_figures),
            "model": self.model,
            "note": self.note,
        }


@dataclass(frozen=True)
class CouncilResult:
    status: str
    reports: tuple[AgentReport, ...]
    chair: ChairNote | None
    sent: dict
    note: str

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "reports": [report.as_dict() for report in self.reports],
            "chair": self.chair.as_dict() if self.chair else None,
            "sent": self.sent,
            "note": self.note,
        }


def council_enabled() -> bool:
    return switched_on("UNDERWRITING_LLM_COUNCIL")


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def _figures(text: str) -> set[str]:
    """The numbers of three or more digits in a text, without separators."""
    return {found.replace(",", "") for found in re.findall(r"\d[\d,]*\d", text) if len(found.replace(",", "")) >= 3}


def unsupported_figures(text: str, material: str) -> tuple[str, ...]:
    known = _figures(material)
    return tuple(sorted(figure for figure in _figures(text) if figure not in known))


def _object(reply: Reply) -> dict | None:
    if reply.status != "OK" or reply.text is None:
        return None
    start, end = reply.text.find("{"), reply.text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        body = json.loads(reply.text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return body if isinstance(body, dict) else None


def _strings(value: object, limit: int = 12) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(" ".join(item.split()) for item in value if isinstance(item, str) and item.strip())[:limit]


def case_material(summary: dict, analysis: CaseAnalysis) -> dict:
    """What an analyst is told about the case: the summary brief and the facts, without the party fields."""
    facts = {}
    for name, label, fact in analysis.risk.named_fields():
        if name in _PARTY_FIELDS:
            continue
        if fact.status is FieldStatus.EXTRACTED and fact.value is not None:
            facts[label] = format_value(fact.value)
        elif fact.status in (FieldStatus.CONFLICT, FieldStatus.NEEDS_REVIEW):
            facts[label] = fact.status.value
    material = build_brief(summary)
    material["facts_from_documents"] = facts
    material["company_rule_findings"] = (summary.get("company_rules") or {}).get("findings", [])
    return material


def _failed(role: str, title: str, reply: Reply) -> AgentReport:
    status = "REFUSED" if reply.status == "REFUSED" else "FAILED"
    note = reply.note or "The reply was not the JSON object asked for."
    return AgentReport(role, title, status, model=reply.model, note=note)


def engineering_report(material_text: str, documents: list[tuple[str, str]], masker: Masker, asker: Asker) -> AgentReport:
    role, title = "ENGINEERING_ANALYST", "Engineering analyst"
    if not documents:
        return AgentReport(role, title, "SKIPPED", note="There is no inspection or engineering report on the case.")
    sent = json.dumps(
        {"case": json.loads(material_text), "reports": [{"name": name, "text": text} for name, text in documents]},
        ensure_ascii=False,
    )
    reply = asker(_ENGINEERING, sent)
    body = _object(reply)
    if body is None:
        return _failed(role, title, reply)
    whole = [(name, _flat(text)) for name, text in documents]
    kept: list[Finding] = []
    dropped = 0
    for item in body.get("findings", []) if isinstance(body.get("findings"), list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("finding"), str):
            dropped += 1
            continue
        basis = []
        for quote in _strings(item.get("quotes")):
            source = next((name for name, text in whole if _flat(quote) and _flat(quote) in text), None)
            if source is not None:
                basis.append(f'{source}: "{masker.unmask(quote)}"')
        if not basis or unsupported_figures(item["finding"], sent):
            dropped += 1
            continue
        kept.append(Finding(str(item.get("topic", ""))[:80], masker.unmask(" ".join(item["finding"].split())), tuple(basis)))
    questions = tuple(masker.unmask(question) for question in _strings(body.get("questions")))
    return AgentReport(role, title, "OK", tuple(kept), questions, dropped, reply.model, _note(reply))


def guidelines_report(material_text: str, clauses: list[dict], masker: Masker, asker: Asker) -> AgentReport:
    role, title = "GUIDELINES_AND_TREATY_ANALYST", "Guidelines and treaty analyst"
    if not clauses:
        return AgentReport(role, title, "SKIPPED", note="No company clause was retrieved for the case.")
    sent = json.dumps({"case": json.loads(material_text), "clauses": clauses}, ensure_ascii=False)
    reply = asker(_GUIDELINES, sent)
    body = _object(reply)
    if body is None:
        return _failed(role, title, reply)
    known = {clause["id"]: clause for clause in clauses}
    kept: list[Finding] = []
    dropped = 0
    for item in body.get("findings", []) if isinstance(body.get("findings"), list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("finding"), str):
            dropped += 1
            continue
        cited = [clause_id for clause_id in _strings(item.get("clauses")) if clause_id in known]
        if not cited or unsupported_figures(item["finding"], sent):
            dropped += 1
            continue
        basis = tuple(f"{clause_id} ({known[clause_id]['source']}, {known[clause_id]['section']})" for clause_id in cited)
        kept.append(Finding(str(item.get("topic", ""))[:80], masker.unmask(" ".join(item["finding"].split())), basis))
    questions = tuple(masker.unmask(question) for question in _strings(body.get("questions")))
    return AgentReport(role, title, "OK", tuple(kept), questions, dropped, reply.model, _note(reply))


def chair_note(material_text: str, reports: list[AgentReport], masker: Masker, asker: Asker) -> ChairNote:
    findings = [
        {"analyst": report.title, "topic": finding.topic, "finding": masker.mask(finding.text)}
        for report in reports
        for finding in report.findings
    ]
    sent = json.dumps({"case": json.loads(material_text), "analyst_findings": findings}, ensure_ascii=False)
    reply = asker(_CHAIR, sent)
    body = _object(reply)
    if body is None or not isinstance(body.get("summary"), str) or not body["summary"].strip():
        status = "REFUSED" if reply.status == "REFUSED" else "FAILED"
        return ChairNote(status, model=reply.model, note=reply.note or "The reply was not the JSON object asked for.")
    summary = " ".join(body["summary"].split())
    lists = [_strings(body.get(key)) for key in ("agreements", "tensions", "questions")]
    everything = " ".join([summary, *(line for group in lists for line in group)])
    invented = unsupported_figures(everything, sent)
    note = _note(reply)
    if invented:
        note += " It states figures that are not in the material it was given; treat those with care."
    return ChairNote(
        "FLAGGED" if invented else "OK",
        masker.unmask(summary),
        *(tuple(masker.unmask(line) for line in group) for group in lists),
        unsupported_figures=invented,
        model=reply.model,
        note=note,
    )


def _note(reply: Reply) -> str:
    note = "Written by a language model. It is not a source of truth and changed no figure, reason, or status."
    if reply.cut_off:
        note += " The reply was cut off at the output limit."
    return note


def run_council(
    summary: dict,
    analysis: CaseAnalysis,
    parsed_documents: list[tuple[object, ParseResult]],
    guidance_hits: list,
    asker: Asker | None = None,
) -> CouncilResult:
    """Run the three roles. `asker` sends one request; when it is None and the switch is off, nothing is sent."""
    if asker is None:
        if not council_enabled():
            return CouncilResult("DISABLED", (), None, {}, "The language-model council is switched off.")
        asker = ask
    names = party_names(
        [
            format_value(getattr(analysis.risk, name).value)
            for name in _PARTY_FIELDS
            if getattr(analysis.risk, name).status is FieldStatus.EXTRACTED and getattr(analysis.risk, name).value is not None
        ]
    )
    masker = Masker(names)
    try:
        material_text = masker.mask_or_fail(json.dumps(case_material(summary, analysis), ensure_ascii=False))
        documents = []
        for document, parsed in parsed_documents:
            if parsed.status is not ParseStatus.PARSED or document.document_type.value not in _ENGINEERING_TYPES:
                continue
            text = "\n".join(span.text for span in parsed.spans)[:_DOCUMENT_LIMIT]
            documents.append((document.filename, masker.mask_or_fail(text)))
    except MaskingFailed as error:
        return CouncilResult("BLOCKED", (), None, {}, f"Nothing was sent: {error}.")
    clauses = [
        {
            "id": hit.clause.clause_id,
            "kind": hit.clause.kind,
            "source": hit.clause.source,
            "section": hit.clause.section,
            "text": hit.clause.text[:_CLAUSE_LIMIT],
        }
        for hit in guidance_hits
        if hit.clause.kind != "TARIFF"
    ]
    reports = [
        engineering_report(material_text, documents, masker, asker),
        guidelines_report(material_text, clauses, masker, asker),
    ]
    chair = chair_note(material_text, reports, masker, asker)
    sent = {
        "reports_sent": [name for name, _text in documents],
        "company_clauses_sent": len(clauses),
        "confidential_clauses_sent": sum(1 for hit in guidance_hits if hit.clause.kind != "TARIFF" and hit.clause.confidential),
        "replaced_with_placeholders": masker.replaced,
    }
    answered = [report for report in reports if report.status == "OK"]
    status = "COMPLETED" if chair.status in ("OK", "FLAGGED") or answered else "FAILED"
    note = (
        "Each analyst's findings were checked against what it was given. The council changed no fact, figure, "
        "referral reason, or status, and it does not decide."
    )
    return CouncilResult(status, tuple(reports), chair, sent, note)
