from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum


class VerificationStatus(Enum):
    VERIFIED = "VERIFIED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"
    SOURCE_UNCLEAR = "SOURCE_UNCLEAR"


class CalculationStatus(Enum):
    SUCCESS = "SUCCESS"
    PARTIAL = "PARTIAL"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    RULE_NOT_FOUND = "RULE_NOT_FOUND"
    MISSING_INPUT = "MISSING_INPUT"
    INVALID_INPUT = "INVALID_INPUT"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    INELIGIBLE = "INELIGIBLE"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"
    SOURCE_UNCLEAR = "SOURCE_UNCLEAR"


@dataclass(frozen=True)
class SourceReference:
    document: str
    page: int | None
    section: str | None
    excerpt: str
    pagination: str
    version: str | None = None
    excerpts: tuple[str, ...] = ()
    page_source: str | None = None

    def as_dict(self) -> dict:
        body = {
            "document": self.document,
            "page": self.page,
            "section": self.section,
            "excerpt": self.excerpt,
            "pagination": self.pagination,
        }
        if self.version is not None:
            body["version"] = self.version
        if self.page_source is not None:
            body["page_source"] = self.page_source
        if self.excerpts:
            body["excerpts"] = list(self.excerpts)
        return body


@dataclass(frozen=True)
class Rule:
    rule_id: str
    policy_type: str
    topic: str
    applicability_conditions: tuple[str, ...]
    required_inputs: tuple[str, ...]
    calculation_method: str
    rate_or_factor: dict | None
    limits: dict | None
    excess_conditions: tuple[str, ...]
    discounts_or_loadings: dict | None
    exceptions: tuple[str, ...]
    conditions: tuple[str, ...]
    source_reference: SourceReference
    verification_status: VerificationStatus
    review_reason: str | None = None


@dataclass(frozen=True)
class MoneyAmount:
    amount: Decimal
    currency: str


@dataclass
class EvaluationInputs:
    tariff_risk_code: str | None = None
    sum_insured: MoneyAmount | None = None
    contract_value: MoneyAmount | None = None
    civil_works_value: MoneyAmount | None = None
    erected_value: MoneyAmount | None = None
    duration_count: int | None = None
    duration_unit: str | None = None
    testing_count: int | None = None
    testing_unit: str | None = None
    earthquake_zone: str | None = None
    earthquake_occupancy: str | None = None
    earthquake_cover: bool | None = None
    earthquake_excess_multiple: Decimal | None = None
    glass_breakage: bool | None = None
    cross_liability: bool | None = None
    expediting_limit: MoneyAmount | None = None
    catalyst_value: MoneyAmount | None = None
    surrounding_flexa: bool | None = None
    reinstatement_percent: Decimal | None = None
    expediting_claim_percent: Decimal | None = None
    escalation_percent: Decimal | None = None
    escalation_amount: MoneyAmount | None = None
    claim_amount: MoneyAmount | None = None
    claim_during_testing: bool | None = None
    indemnity_amount: MoneyAmount | None = None
    incurred_amount: MoneyAmount | None = None
    customs_amount: MoneyAmount | None = None
    customs_incurred: MoneyAmount | None = None
    requested_tpl: MoneyAmount | None = None
    surrounding_limit: MoneyAmount | None = None
    debris_limit: MoneyAmount | None = None
    basic_rate_per_mille: Decimal | None = None
    basic_rate_origin: str | None = None
    voluntary_excess_multiple: Decimal | None = None
    normal_excess_multiple: Decimal | None = None
    companion_excess_multiple: Decimal | None = None
    claims_ratio_percent: Decimal | None = None
    extension_rate_per_mille: Decimal | None = None
    subject_premium: MoneyAmount | None = None
    cpm_sum_insured: MoneyAmount | None = None
    cpm_selected: bool | None = None
    testing_excess: MoneyAmount | None = None
    site_unprotected: bool | None = None
    air_freight_selected: bool | None = None
    customs_selected: bool | None = None
    location_in_india: bool | None = None
    blocked: dict[str, str] = field(default_factory=dict)
    manual: dict[str, str] = field(default_factory=dict)
    derived: dict[str, str] = field(default_factory=dict)


@dataclass
class RuleOutcome:
    rule_id: str
    policy_type: str
    topic: str
    status: str
    verification_status: str
    inputs: dict
    formula: str
    source: dict
    rate: str | None = None
    rate_unit: str | None = None
    premium: str | None = None
    currency: str | None = None
    excess: str | None = None
    limit: str | None = None
    chargeable_base: str | None = None
    conditions: tuple[str, ...] = ()
    missing_inputs: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    review_reasons: tuple[str, ...] = ()
    rounding: str | None = None
    intermediates: dict | None = None

    def as_dict(self) -> dict:
        body: dict = {
            "rule_id": self.rule_id,
            "policy_type": self.policy_type,
            "topic": self.topic,
            "status": self.status,
            "verification_status": self.verification_status,
            "inputs": self.inputs,
            "formula": self.formula,
            "conditions": list(self.conditions),
            "source": self.source,
        }
        for key in (
            "rate",
            "rate_unit",
            "premium",
            "currency",
            "excess",
            "limit",
            "chargeable_base",
            "rounding",
        ):
            value = getattr(self, key)
            if value is not None:
                body[key] = value
        if self.intermediates:
            body["intermediates"] = self.intermediates
        if self.missing_inputs:
            body["missing_inputs"] = list(self.missing_inputs)
        if self.warnings:
            body["warnings"] = list(self.warnings)
        if self.review_reasons:
            body["review_reasons"] = list(self.review_reasons)
        return body


@dataclass
class TariffRun:
    case_id: str | None
    policy_type: str
    calculation_status: str
    rules_evaluated: tuple[str, ...]
    results: tuple[RuleOutcome, ...]
    missing_inputs: tuple[str, ...]
    warnings: tuple[str, ...]
    review_reasons: tuple[str, ...]
    manual_inputs: dict[str, str] = field(default_factory=dict)
    derived_inputs: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "case_id": self.case_id,
            "manual_inputs": dict(self.manual_inputs),
            "derived_inputs": dict(self.derived_inputs),
            "policy_type": self.policy_type,
            "calculation_status": self.calculation_status,
            "rules_evaluated": list(self.rules_evaluated),
            "results": [item.as_dict() for item in self.results],
            "missing_inputs": list(self.missing_inputs),
            "warnings": list(self.warnings),
            "review_reasons": list(self.review_reasons),
        }
