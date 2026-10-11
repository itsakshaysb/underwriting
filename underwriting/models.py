from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class PolicyType(Enum):
    CAR = "CAR"
    EAR = "EAR"
    UNKNOWN = "UNKNOWN"


class CaseStatus(Enum):
    DRAFT = "DRAFT"
    RECEIVED = "RECEIVED"
    PROCESSING = "PROCESSING"
    READY_FOR_ANALYSIS = "READY_FOR_ANALYSIS"


class DocumentType(Enum):
    RFQ = "RFQ"
    PROPOSAL = "PROPOSAL"
    BOQ = "BOQ"
    SCHEDULE = "SCHEDULE"
    RISK_INSPECTION = "RISK_INSPECTION"
    ENGINEERING_REPORT = "ENGINEERING_REPORT"
    CONTRACT = "CONTRACT"
    EQUIPMENT_LIST = "EQUIPMENT_LIST"
    OTHER = "OTHER"


class DocumentStatus(Enum):
    UPLOADED = "UPLOADED"


USER_POLICY_TYPES = (PolicyType.CAR, PolicyType.EAR)


@dataclass
class Document:
    document_id: str
    filename: str
    document_type: DocumentType
    file_reference: str
    uploaded_at: datetime
    status: DocumentStatus


@dataclass
class Case:
    case_id: str
    policy_type: PolicyType
    status: CaseStatus
    created_at: datetime
    updated_at: datetime
    documents: list[Document] = field(default_factory=list)
