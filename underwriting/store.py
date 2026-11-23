import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from underwriting.document_intelligence.ingestion import build_analysis
from underwriting.document_intelligence.limits import MAX_UPLOAD_BYTES
from underwriting.document_intelligence.models import CaseAnalysis
from underwriting.agents.commentary import Commentator
from underwriting.agents.council import CouncilResult, council_enabled, run_council
from underwriting.agents.proposals import NoProseReader, ProposalSet, ProseReader, configured_prose_reader, propose
from underwriting.document_intelligence.ingestion import parse_document
from underwriting.document_intelligence.models import failed_parse
from underwriting.chair.summary import UnderwritingSummary, build_inputs, build_summary
from underwriting.manual_inputs import clean_manual
from underwriting.tariff_engine.engine import evaluate
from underwriting.tariff_engine.models import TariffRun
from underwriting.document_intelligence.models import FieldStatus
from underwriting.document_intelligence.values import format_value
from underwriting.models import (
    CASE_DETAILS,
    USER_POLICY_TYPES,
    AuditEvent,
    Case,
    CaseStatus,
    Decision,
    DecisionOutcome,
    Document,
    DocumentStatus,
    DocumentType,
    PolicyType,
)

_MAGIC = {
    ".pdf": b"%PDF",
    ".xlsx": b"PK",
    ".docx": b"PK",
    ".doc": b"\xd0\xcf\x11\xe0",
}


class CaseNotFound(KeyError):
    pass


class RejectedUpload(ValueError):
    pass


class FileTooLarge(RejectedUpload):
    pass


class CaseStore:
    def __init__(
        self,
        root: Path,
        max_upload_bytes: int = MAX_UPLOAD_BYTES,
        commentator: Commentator | None = None,
        prose_reader: ProseReader | None = None,
        council_asker=None,
    ) -> None:
        self.root = root
        self.max_upload_bytes = max_upload_bytes
        self.commentator = commentator
        self.prose_reader = prose_reader
        self.council_asker = council_asker
        self._councils: dict[str, CouncilResult] = {}
        self._proposals: dict[str, ProposalSet] = {}
        self._cases: dict[str, Case] = {}
        self._analyses: dict[str, CaseAnalysis] = {}
        self._tariffs: dict[str, TariffRun] = {}
        self._manual: dict[str, dict[str, str]] = {}
        self._manual_errors: dict[str, dict[str, str]] = {}
        self._summaries: dict[str, UnderwritingSummary] = {}
        self._to_restore: set[str] = set()
        self._lock = threading.RLock()
        self._load()

    def create_case(self, policy_type: PolicyType) -> Case:
        if policy_type not in USER_POLICY_TYPES:
            raise RejectedUpload("policy type must be CAR or EAR")
        with self._lock:
            now = datetime.now(timezone.utc)
            case = Case(
                case_id=self._new_id(),
                policy_type=policy_type,
                status=CaseStatus.DRAFT,
                created_at=now,
                updated_at=now,
            )
            self._cases[case.case_id] = case
            self._log(case, "CASE_CREATED", f"{policy_type.value} case opened")
            self._save()
            return case

    def add_document(
        self,
        case_id: str,
        filename: str,
        document_type: DocumentType,
        data: bytes,
    ) -> Document:
        with self._lock:
            case = self.get_case(case_id)
            safe_name = accepted_filename(filename, data)
            if len(data) > self.max_upload_bytes:
                raise FileTooLarge(f"file exceeds the {_limit_label(self.max_upload_bytes)} upload limit")
            document_id = self._new_id()
            relative = f"{case.case_id}/{document_id}/{safe_name}"
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            document = Document(
                document_id=document_id,
                filename=safe_name,
                document_type=document_type,
                file_reference=relative,
                uploaded_at=datetime.now(timezone.utc),
                status=DocumentStatus.UPLOADED,
            )
            case.documents.append(document)
            case.updated_at = document.uploaded_at
            case.status = CaseStatus.RECEIVED
            self._analyses.pop(case_id, None)
            self._tariffs.pop(case_id, None)
            self._summaries.pop(case_id, None)
            self._proposals.pop(case_id, None)
            self._councils.pop(case_id, None)
            self._log(case, "DOCUMENT_UPLOADED", f"{safe_name} as {document_type.value}")
            self._withdraw_decision(case, "a document was added")
            self._save()
            return document

    def get_case(self, case_id: str) -> Case:
        with self._lock:
            try:
                case = self._cases[case_id]
            except KeyError as error:
                raise CaseNotFound(case_id) from error
            if case_id in self._to_restore:
                self._restore(case)
            return case

    def _restore(self, case: Case) -> None:
        """After a restart, work out again what had been run before it.

        Analyses and summaries are not saved. The history says what had been run since the last change, and the same
        documents and entered values give the same result. Nothing is sent to a language model here, so a summary
        rebuilt this way has no commentary. If the rules have changed since, so that the result differs from the one
        on the dashboard, the dashboard is updated and the history says so.
        """
        self._to_restore.discard(case.case_id)
        analysed = summarised = False
        for event in case.history:
            if event.action == "DOCUMENT_UPLOADED":
                analysed = summarised = False
            elif event.action == "DOCUMENTS_ANALYSED":
                analysed, summarised = True, False
            elif event.action == "UNDERWRITING_RUN":
                analysed = summarised = True
            elif event.action == "INPUTS_ENTERED":
                summarised = False
        if not analysed:
            return
        analysis = build_analysis(case, self.root)
        self._analyses[case.case_id] = analysis
        if not summarised:
            return
        summary = build_summary(case, analysis, self._manual.get(case.case_id, {}), None)
        self._summaries[case.case_id] = summary
        self._tariffs[case.case_id] = summary.tariff
        total = summary.premium.total
        shown = f"{summary.premium.currency} {total}" if total is not None else ""
        before = (case.headline.get("summary_status", ""), case.headline.get("premium_total", ""))
        if before != (summary.status, shown):
            self._log(
                case,
                "SUMMARY_RECALCULATED",
                f"after a restart the rules give {summary.status}; total {shown or 'not given'} "
                f"(was {before[0] or 'not run'}; total {before[1] or 'not given'})",
            )
            case.headline.update(summary_status=summary.status, premium_total=shown)
            self._save()

    def list_cases(self) -> list[Case]:
        with self._lock:
            return sorted(self._cases.values(), key=lambda case: case.created_at)

    def get_analysis(self, case_id: str) -> CaseAnalysis | None:
        with self._lock:
            self.get_case(case_id)
            return self._analyses.get(case_id)

    def analyze(self, case_id: str) -> CaseAnalysis:
        with self._lock:
            case = self.get_case(case_id)
            case.status = CaseStatus.PROCESSING
            analysis = build_analysis(case, self.root)
            self._analyses[case_id] = analysis
            self._tariffs.pop(case_id, None)
            self._summaries.pop(case_id, None)
            if case.decision is not None:
                # Reading the same documents again changes nothing the decision rested on.
                case.status = self._decided_status(case.decision.outcome)
            elif case.documents:
                case.status = CaseStatus.READY_FOR_ANALYSIS
            else:
                case.status = CaseStatus.DRAFT
            read = sum(1 for _name, _label, fact in analysis.risk.named_fields() if fact.status is FieldStatus.EXTRACTED)
            self._log(case, "DOCUMENTS_ANALYSED", f"{len(case.documents)} documents, {read} fields read")
            self._save()
            return analysis

    def get_manual(self, case_id: str) -> dict[str, str]:
        with self._lock:
            self.get_case(case_id)
            return dict(self._manual.get(case_id, {}))

    def set_manual(self, case_id: str, form: dict[str, str]) -> dict[str, str]:
        """Replace the values a person entered for the case. Returns the reason for each value that was refused."""
        with self._lock:
            case = self.get_case(case_id)
            accepted, errors = clean_manual(form)
            before = self._manual.get(case_id, {})
            self._manual[case_id] = accepted
            self._manual_errors[case_id] = errors
            self._tariffs.pop(case_id, None)
            self._summaries.pop(case_id, None)
            self._councils.pop(case_id, None)
            case.updated_at = datetime.now(timezone.utc)
            changed = sorted(name for name in set(before) | set(accepted) if before.get(name) != accepted.get(name))
            if changed:
                shown = ", ".join(f"{name}={accepted.get(name, 'cleared')}" for name in changed)
                self._log(case, "INPUTS_ENTERED", shown)
                self._withdraw_decision(case, "the entered values changed")
            self._save()
            return errors

    def set_details(self, case_id: str, form: dict[str, str]) -> None:
        """Record the case's own details: project name, broker, date received, assigned reviewer."""
        with self._lock:
            case = self.get_case(case_id)
            details = {}
            for name, label, longest in CASE_DETAILS:
                value = " ".join(form.get(name, "").split())[:longest]
                if not value:
                    continue
                if name == "received_on":
                    try:
                        value = datetime.strptime(value, "%Y-%m-%d").date().isoformat()
                    except ValueError as error:
                        raise RejectedUpload(f"{label} must be a date written as YYYY-MM-DD") from error
                details[name] = value
            changed = sorted(name for name in set(case.details) | set(details) if case.details.get(name) != details.get(name))
            if not changed:
                return
            case.details = details
            case.updated_at = datetime.now(timezone.utc)
            self._log(case, "DETAILS_UPDATED", ", ".join(f"{name}={details.get(name, 'cleared')}" for name in changed))
            self._save()

    def take_manual_errors(self, case_id: str) -> dict[str, str]:
        with self._lock:
            return self._manual_errors.pop(case_id, {})

    def prose_reading_enabled(self) -> bool:
        return not isinstance(self.prose_reader or configured_prose_reader(), NoProseReader)

    def get_proposals(self, case_id: str) -> ProposalSet | None:
        with self._lock:
            self.get_case(case_id)
            return self._proposals.get(case_id)

    def run_proposals(self, case_id: str) -> ProposalSet:
        """Ask the language model, if it is switched on, to point to values written in prose. Proposals only."""
        with self._lock:
            case = self.get_case(case_id)
            reader = self.prose_reader or configured_prose_reader()
            if isinstance(reader, NoProseReader):
                result = propose(case, None, [], reader)
                self._proposals[case_id] = result
                return result
            analysis = self._analyses.get(case_id) or self.analyze(case_id)
            result = propose(case, analysis, self._parsed_documents(case), reader)
            self._proposals[case_id] = result
            self._log(
                case,
                "PROSE_READ_BY_LANGUAGE_MODEL",
                f"{result.status}: {len(result.proposals)} proposals kept, {result.discarded} discarded",
            )
            self._save()
            return result

    def accept_proposal(self, case_id: str, index: int) -> None:
        """Enter a proposed value as the underwriter's own. Only the person's acceptance makes it usable."""
        with self._lock:
            case = self.get_case(case_id)
            held = self._proposals.get(case_id)
            if held is None or not 0 <= index < len(held.proposals):
                raise RejectedUpload("that proposal is no longer on the case")
            chosen = held.proposals[index]
            if chosen.manual_field is None or chosen.manual_value is None:
                raise RejectedUpload("that proposal has no underwriter input to fill")
            entered = dict(self._manual.get(case_id, {}))
            entered[chosen.manual_field] = chosen.manual_value
            self._log(
                case,
                "PROPOSAL_ACCEPTED",
                f"{chosen.manual_field}={chosen.manual_value}, from {chosen.filename}: \"{chosen.quote}\"",
            )
            self.set_manual(case_id, entered)

    def _parsed_documents(self, case: Case) -> list:
        parsed = []
        for document in case.documents:
            try:
                data = (self.root / document.file_reference).read_bytes()
            except OSError:
                parsed.append((document, failed_parse("stored file is missing")))
                continue
            parsed.append((document, parse_document(document.filename, data)))
        return parsed

    def council_available(self) -> bool:
        return self.council_asker is not None or council_enabled()

    def get_council(self, case_id: str) -> CouncilResult | None:
        with self._lock:
            self.get_case(case_id)
            return self._councils.get(case_id)

    def run_council(self, case_id: str) -> CouncilResult:
        """Ask the language-model council to comment on the current summary. It changes nothing in the summary."""
        with self._lock:
            case = self.get_case(case_id)
            summary = self._summaries.get(case_id)
            analysis = self._analyses.get(case_id)
            if summary is None or analysis is None:
                raise RejectedUpload("run the underwriting summary before asking the council")
            if not self.council_available():
                result = run_council(summary.as_dict(), analysis, [], [], None)
                self._councils[case_id] = result
                return result
            hits = list(summary.guidance.hits) if summary.guidance else []
            result = run_council(summary.as_dict(), analysis, self._parsed_documents(case), hits, self.council_asker)
            self._councils[case_id] = result
            kept = sum(len(report.findings) for report in result.reports)
            dropped = sum(report.dropped for report in result.reports)
            self._log(case, "COUNCIL_ASKED", f"{result.status}: {kept} findings kept, {dropped} dropped")
            self._save()
            return result

    def get_summary(self, case_id: str) -> UnderwritingSummary | None:
        with self._lock:
            self.get_case(case_id)
            return self._summaries.get(case_id)

    def run_underwriting(self, case_id: str) -> UnderwritingSummary:
        """Run every stage after document reading and keep the summary. Reads the documents first if needed."""
        with self._lock:
            case = self.get_case(case_id)
            analysis = self._analyses.get(case_id) or self.analyze(case_id)
            summary = build_summary(case, analysis, self._manual.get(case_id, {}), self.commentator)
            self._summaries[case_id] = summary
            self._tariffs[case_id] = summary.tariff
            self._councils.pop(case_id, None)
            total = summary.premium.total
            case.headline = {
                "insured": _shown(analysis.risk.insured),
                "principal": _shown(analysis.risk.principal),
                "summary_status": summary.status,
                "premium_total": f"{summary.premium.currency} {total}" if total is not None else "",
            }
            if case.decision is None:
                case.status = CaseStatus.UNDERWRITING_REVIEW
            case.updated_at = datetime.now(timezone.utc)
            self._log(case, "UNDERWRITING_RUN", f"{summary.status}; total {case.headline['premium_total'] or 'not given'}")
            self._save()
            return summary

    def record_decision(self, case_id: str, outcome: str, reviewer: str, notes: str) -> Decision:
        """Record what the underwriter decided. A summary must have been run, and a reviewer must be named."""
        with self._lock:
            case = self.get_case(case_id)
            summary = self._summaries.get(case_id)
            if summary is None:
                raise RejectedUpload("run the underwriting summary before recording a decision")
            name = " ".join(reviewer.split())
            if not name:
                raise RejectedUpload("the reviewer's name is required")
            try:
                chosen = DecisionOutcome(outcome)
            except ValueError as error:
                raise RejectedUpload("the decision is not one of the listed outcomes") from error
            now = datetime.now(timezone.utc)
            decision = Decision(chosen, name[:120], notes.strip()[:4000], now, summary.status, summary.premium.total)
            case.decision = decision
            case.status = self._decided_status(chosen)
            case.updated_at = now
            self._log(case, "DECISION_RECORDED", f"{chosen.value} by {decision.reviewer}")
            self._save()
            return decision

    def get_tariff(self, case_id: str) -> TariffRun | None:
        with self._lock:
            self.get_case(case_id)
            return self._tariffs.get(case_id)

    def evaluate_tariff(self, case_id: str) -> TariffRun:
        with self._lock:
            case = self.get_case(case_id)
            analysis = self._analyses.get(case_id)
            if analysis is None:
                run = TariffRun(
                    case_id=case.case_id,
                    policy_type=case.policy_type.value,
                    calculation_status="MISSING_INPUT",
                    rules_evaluated=(),
                    results=(),
                    missing_inputs=("structured_risk",),
                    warnings=(),
                    review_reasons=(
                        "Document analysis has not been run, so there is no Structured Risk to evaluate.",
                    ),
                )
            else:
                inputs, _zone = build_inputs(analysis, self._manual.get(case_id, {}))
                run = evaluate(case.policy_type.value, inputs, case_id=case.case_id)
            self._tariffs[case_id] = run
            return run

    @staticmethod
    def _decided_status(outcome: DecisionOutcome) -> CaseStatus:
        return {
            DecisionOutcome.REFER_TO_HIGHER_AUTHORITY: CaseStatus.REFERRED,
            DecisionOutcome.AWAITING_INFORMATION: CaseStatus.UNDERWRITING_REVIEW,
        }.get(outcome, CaseStatus.COMPLETED)

    def _log(self, case: Case, action: str, detail: str) -> None:
        case.history.append(AuditEvent(datetime.now(timezone.utc), action, detail))

    def _withdraw_decision(self, case: Case, why: str) -> None:
        """A decision rests on the case as it stood. When the case changes, the decision no longer stands."""
        if case.decision is None:
            return
        self._log(case, "DECISION_WITHDRAWN", f"{case.decision.outcome.value} by {case.decision.reviewer} no longer stands: {why}")
        case.decision = None

    def _save(self) -> None:
        """Write the cases, their document records, and the entered values. Analyses are rebuilt on request."""
        body = {
            "cases": [
                {
                    "case_id": case.case_id,
                    "policy_type": case.policy_type.value,
                    "status": case.status.value,
                    "created_at": case.created_at.isoformat(),
                    "updated_at": case.updated_at.isoformat(),
                    "manual_inputs": self._manual.get(case.case_id, {}),
                    "headline": case.headline,
                    "details": case.details,
                    "decision": None
                    if case.decision is None
                    else {
                        "outcome": case.decision.outcome.value,
                        "reviewer": case.decision.reviewer,
                        "notes": case.decision.notes,
                        "decided_at": case.decision.decided_at.isoformat(),
                        "summary_status": case.decision.summary_status,
                        "premium_total": case.decision.premium_total,
                    },
                    "history": [
                        {"at": event.at.isoformat(), "action": event.action, "detail": event.detail}
                        for event in case.history
                    ],
                    "documents": [
                        {
                            "document_id": document.document_id,
                            "filename": document.filename,
                            "document_type": document.document_type.value,
                            "file_reference": document.file_reference,
                            "uploaded_at": document.uploaded_at.isoformat(),
                            "status": document.status.value,
                        }
                        for document in case.documents
                    ],
                }
                for case in self._cases.values()
            ]
        }
        self.root.mkdir(parents=True, exist_ok=True)
        temporary = self.root / "cases.json.tmp"
        temporary.write_text(json.dumps(body, indent=2), encoding="utf-8")
        temporary.replace(self.root / "cases.json")

    def _load(self) -> None:
        path = self.root / "cases.json"
        if not path.is_file():
            return
        body = json.loads(path.read_text(encoding="utf-8"))
        for raw in body.get("cases", []):
            case = Case(
                case_id=raw["case_id"],
                policy_type=PolicyType(raw["policy_type"]),
                status=CaseStatus(raw["status"]),
                created_at=datetime.fromisoformat(raw["created_at"]),
                updated_at=datetime.fromisoformat(raw["updated_at"]),
                documents=[
                    Document(
                        document_id=item["document_id"],
                        filename=item["filename"],
                        document_type=DocumentType(item["document_type"]),
                        file_reference=item["file_reference"],
                        uploaded_at=datetime.fromisoformat(item["uploaded_at"]),
                        status=DocumentStatus(item["status"]),
                    )
                    for item in raw["documents"]
                ],
            )
            case.headline = dict(raw.get("headline") or {})
            case.details = dict(raw.get("details") or {})
            case.history = [
                AuditEvent(datetime.fromisoformat(item["at"]), item["action"], item["detail"])
                for item in raw.get("history", [])
            ]
            decided = raw.get("decision")
            if decided:
                case.decision = Decision(
                    DecisionOutcome(decided["outcome"]),
                    decided["reviewer"],
                    decided["notes"],
                    datetime.fromisoformat(decided["decided_at"]),
                    decided["summary_status"],
                    decided["premium_total"],
                )
            self._cases[case.case_id] = case
            self._to_restore.add(case.case_id)
            if raw.get("manual_inputs"):
                self._manual[case.case_id] = dict(raw["manual_inputs"])

    def _new_id(self) -> str:
        case_id = uuid.uuid4().hex
        while case_id in self._cases or any(
            document.document_id == case_id
            for case in self._cases.values()
            for document in case.documents
        ):
            case_id = uuid.uuid4().hex
        return case_id


def _shown(fact, limit: int = 80) -> str:
    """A fact for the dashboard line, shortened at a word if it is long."""
    if fact.status is not FieldStatus.EXTRACTED or fact.value is None:
        return ""
    value = format_value(fact.value)
    if len(value) <= limit:
        return value
    return value[: limit - 1].rsplit(" ", 1)[0].rstrip(",.;") + "…"


def _limit_label(size: int) -> str:
    if size % (1024 * 1024) == 0:
        return f"{size // (1024 * 1024)} MB"
    return f"{size} bytes"


def accepted_filename(filename: str, data: bytes) -> str:
    name = Path(filename).name
    if name in ("", ".", ".."):
        raise RejectedUpload("filename is required")
    magic = _MAGIC.get(Path(name).suffix.lower())
    if magic is None or not data.startswith(magic):
        raise RejectedUpload("file must be a PDF, DOC, DOCX, or XLSX")
    return name
