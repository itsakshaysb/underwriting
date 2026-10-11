import uuid
from datetime import datetime, timezone
from pathlib import Path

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


class CaseStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._cases: dict[str, Case] = {}

    def create_case(self, policy_type: PolicyType) -> Case:
        if policy_type not in USER_POLICY_TYPES:
            raise RejectedUpload("policy type must be CAR or EAR")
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
        case = self.get_case(case_id)
        safe_name = accepted_filename(filename, data)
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
        return document

    def get_case(self, case_id: str) -> Case:
        try:
            return self._cases[case_id]
        except KeyError as error:
            raise CaseNotFound(case_id) from error

    def list_cases(self) -> list[Case]:
        return sorted(self._cases.values(), key=lambda case: case.created_at)

    def _new_id(self) -> str:
        case_id = uuid.uuid4().hex
        while case_id in self._cases or any(
            document.document_id == case_id
            for case in self._cases.values()
            for document in case.documents
        ):
            case_id = uuid.uuid4().hex
        return case_id


def accepted_filename(filename: str, data: bytes) -> str:
    name = Path(filename).name
    if name in ("", ".", ".."):
        raise RejectedUpload("filename is required")
    magic = _MAGIC.get(Path(name).suffix.lower())
    if magic is None or not data.startswith(magic):
        raise RejectedUpload("file must be a PDF, DOC, DOCX, or XLSX")
    return name
