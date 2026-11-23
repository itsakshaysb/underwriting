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
    UNDERWRITING_REVIEW = "UNDERWRITING_REVIEW"
    REFERRED = "REFERRED"
    COMPLETED = "COMPLETED"


class DecisionOutcome(Enum):
    """What the underwriter decided. The application records it and never chooses it."""

    PROCEED_TO_QUOTE = "PROCEED_TO_QUOTE"
    REFER_TO_HIGHER_AUTHORITY = "REFER_TO_HIGHER_AUTHORITY"
    AWAITING_INFORMATION = "AWAITING_INFORMATION"
    DECLINE = "DECLINE"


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


@dataclass(frozen=True)
class AuditEvent:
    at: datetime
    action: str
    detail: str


@dataclass(frozen=True)
class Decision:
    outcome: DecisionOutcome
    reviewer: str
    notes: str
    decided_at: datetime
    summary_status: str
    premium_total: str | None


@dataclass
class Case:
    case_id: str
    policy_type: PolicyType
    status: CaseStatus
    created_at: datetime
    updated_at: datetime
    documents: list[Document] = field(default_factory=list)
    history: list[AuditEvent] = field(default_factory=list)
    decision: Decision | None = None
    headline: dict[str, str] = field(default_factory=dict)
    details: dict[str, str] = field(default_factory=dict)


CASE_DETAILS = (
    ("project_name", "Project name", 120),
    ("broker", "Broker or intermediary", 120),
    ("received_on", "Submission received on (YYYY-MM-DD)", 10),
    ("assigned_reviewer", "Assigned reviewer", 120),
)
