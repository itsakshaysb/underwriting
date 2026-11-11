import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from underwriting.document_intelligence.ingestion import build_analysis
from underwriting.document_intelligence.limits import MAX_UPLOAD_BYTES
from underwriting.document_intelligence.models import CaseAnalysis
from underwriting.agents.commentary import Commentator
from underwriting.chair.summary import UnderwritingSummary, build_inputs, build_summary
from underwriting.manual_inputs import clean_manual
from underwriting.tariff_engine.engine import evaluate
from underwriting.tariff_engine.models import TariffRun
from underwriting.models import (
    USER_POLICY_TYPES,
    Case,
    CaseStatus,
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
    ) -> None:
        self.root = root
        self.max_upload_bytes = max_upload_bytes
        self.commentator = commentator
        self._cases: dict[str, Case] = {}
        self._analyses: dict[str, CaseAnalysis] = {}
        self._tariffs: dict[str, TariffRun] = {}
        self._manual: dict[str, dict[str, str]] = {}
        self._manual_errors: dict[str, dict[str, str]] = {}
        self._summaries: dict[str, UnderwritingSummary] = {}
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
            self._save()
            return document

    def get_case(self, case_id: str) -> Case:
        with self._lock:
            try:
                return self._cases[case_id]
            except KeyError as error:
                raise CaseNotFound(case_id) from error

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
            if case.documents:
                case.status = CaseStatus.READY_FOR_ANALYSIS
            else:
                case.status = CaseStatus.DRAFT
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
            self._manual[case_id] = accepted
            self._manual_errors[case_id] = errors
            self._tariffs.pop(case_id, None)
            self._summaries.pop(case_id, None)
            case.updated_at = datetime.now(timezone.utc)
            self._save()
            return errors

    def take_manual_errors(self, case_id: str) -> dict[str, str]:
        with self._lock:
            return self._manual_errors.pop(case_id, {})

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
            return summary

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
            self._cases[case.case_id] = case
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
