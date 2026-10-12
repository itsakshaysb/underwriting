import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from underwriting.document_intelligence.ingestion import build_analysis
from underwriting.document_intelligence.limits import MAX_UPLOAD_BYTES
from underwriting.document_intelligence.models import CaseAnalysis
from underwriting.tariff_engine.engine import evaluate
from underwriting.tariff_engine.models import TariffRun
from underwriting.tariff_engine.structured import inputs_from_risk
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
    def __init__(self, root: Path, max_upload_bytes: int = MAX_UPLOAD_BYTES) -> None:
        self.root = root
        self.max_upload_bytes = max_upload_bytes
        self._cases: dict[str, Case] = {}
        self._analyses: dict[str, CaseAnalysis] = {}
        self._tariffs: dict[str, TariffRun] = {}
        self._lock = threading.RLock()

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
            self._analyses.pop(case_id, None)
            self._tariffs.pop(case_id, None)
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
            analysis = build_analysis(case, self.root)
            self._analyses[case_id] = analysis
            self._tariffs.pop(case_id, None)
            return analysis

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
                run = evaluate(
                    case.policy_type.value,
                    inputs_from_risk(analysis.risk),
                    case_id=case.case_id,
                )
            self._tariffs[case_id] = run
            return run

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
