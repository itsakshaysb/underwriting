"""Collect the reasons a case needs a person's attention. Every reason comes from a recorded state or a tariff clause."""

from dataclasses import dataclass

from underwriting.addon_engine.engine import AddOnResult
from underwriting.chair.checklist import DocumentChecklist
from underwriting.chair.premium import PremiumSummary
from underwriting.classifier.policy import PolicyClassification
from underwriting.document_intelligence.models import CaseAnalysis, FieldStatus, ParseStatus
from underwriting.exposure_engine.exposure import Exposure
from underwriting.exposure_engine.zones import ZoneResolution
from underwriting.knowledge_base.company_rules import CompanyCheck
from underwriting.tariff_engine.models import EvaluationInputs, TariffRun


@dataclass(frozen=True)
class ReferralReason:
    code: str
    reason: str
    basis: str

    def as_dict(self) -> dict:
        return {"code": self.code, "reason": self.reason, "basis": self.basis}


@dataclass(frozen=True)
class ReferralAssessment:
    status: str
    reasons: tuple[ReferralReason, ...]

    def as_dict(self) -> dict:
        return {"status": self.status, "reasons": [reason.as_dict() for reason in self.reasons]}


def assess_referral(
    analysis: CaseAnalysis,
    inputs: EvaluationInputs,
    classification: PolicyClassification,
    zone: ZoneResolution,
    exposures: tuple[Exposure, ...],
    run: TariffRun,
    addons: AddOnResult,
    premium: PremiumSummary,
    checklist: DocumentChecklist,
    company: CompanyCheck | None = None,
) -> ReferralAssessment:
    reasons: list[ReferralReason] = []

    def add(code: str, reason: str, basis: str) -> None:
        candidate = ReferralReason(code, reason, basis)
        if candidate not in reasons:
            reasons.append(candidate)

    for name, label, fact in analysis.risk.named_fields():
        if fact.status is FieldStatus.CONFLICT and name not in inputs.manual:
            add("FACT_CONFLICT", f"{label}: the documents give different values", "document analysis")
        elif fact.status in (FieldStatus.NEEDS_REVIEW, FieldStatus.EXTRACTION_FAILED) and name not in inputs.manual:
            add("FACT_NEEDS_REVIEW", f"{label}: the value could not be read with certainty", "document analysis")
    for document in analysis.documents:
        if document.parse_status is not ParseStatus.PARSED:
            add(
                "DOCUMENT_NOT_READ",
                f"{document.filename}: {document.parse_status.value} {document.message or ''}".strip(),
                "document analysis",
            )
        if document.classification.discrepancy:
            add(
                "DOCUMENT_TYPE_DISCREPANCY",
                f"{document.filename} was uploaded as {document.classification.manual_type} and reads as {document.classification.classified_type}",
                "document classification",
            )
    if classification.status == "DISCREPANCY":
        add("POLICY_TYPE_DISCREPANCY", "; ".join(classification.reasons), "CAR General Regulation 1")
    if zone.status == "CONFLICT":
        add("EARTHQUAKE_ZONE_CONFLICT", zone.detail, "documents and the Eq Zone sheet")
    for exposure in exposures:
        if exposure.code == "OUT_OF_TARIFF":
            add("OUT_OF_TARIFF", exposure.detail, exposure.tariff_reference or "tariff annex")
        if exposure.code == "SCHEDULE_ROW_NOTES":
            add("SCHEDULE_ROW", f"{exposure.title}: {exposure.detail}", exposure.basis)
    for outcome in run.results:
        if outcome.status == "INELIGIBLE" and outcome.topic == "eligibility":
            add("TARIFF_INELIGIBLE", "; ".join(outcome.review_reasons) or "the tariff jurisdiction is not met", outcome.rule_id)
        if outcome.topic == "fire_protection" and inputs.site_unprotected is None:
            continue
        if outcome.verification_status == "VERIFIED" and outcome.status in ("NEEDS_REVIEW", "INVALID_INPUT"):
            add("TARIFF_RULE_REVIEW", f"{outcome.rule_id}: " + ("; ".join(outcome.review_reasons) or outcome.status), outcome.rule_id)
    for name, state in inputs.blocked.items():
        if name == "earthquake_zone" and zone.status == "CONFLICT":
            continue
        add("INPUT_NOT_USED", f"{name} is {state} and was not used in any calculation", "tariff inputs")
    for addon in addons.requested:
        if addon.status == "REFERENCE_NOT_AGREED":
            add("ADDON_NOT_GENERALLY_GIVEN", f"{addon.requested}: the reference list says not agreed", _cell(addon.reference))
        elif addon.status == "REFERENCE_SAYS_REFER":
            add("ADDON_REFER", f"{addon.requested}: {addon.reference['remark'] if addon.reference else ''}", _cell(addon.reference))
        elif addon.status in ("NOT_IN_REFERENCE_LIST", "REFERENCE_AMBIGUOUS", "REFERENCE_HAS_NO_REMARK"):
            add("ADDON_NO_REFERENCE_POSITION", f"{addon.requested}: no single reference position was found", "add-on reference list")
    if company is not None:
        label = "company rule (FICTIONAL SAMPLE)" if company.fictional else "company rule"
        for finding in company.findings:
            if finding.refers:
                add(f"COMPANY_{finding.code}", finding.detail, f"{label}, clause {finding.clause_id}")
    if not premium.basic_premium_rated:
        add("PREMIUM_NOT_RATED", "the basic premium was not rated", "tariff evaluation")
    for line in premium.attention:
        detail = line.split(": ", 1)[-1]
        if any(detail in reason.reason for reason in reasons):
            continue
        add("PREMIUM_ATTENTION", line, "premium summary")
    for item in checklist.missing:
        add("DOCUMENT_MISSING", f"not on the case: {item}", "document checklist")
    status = "REFERRAL_TRIGGERS_PRESENT" if reasons else "NO_TRIGGER_FOUND"
    return ReferralAssessment(status, tuple(reasons))


def _cell(reference: dict | None) -> str:
    if not reference:
        return "add-on reference list"
    return f"add-on reference list, sheet {reference['sheet']} cell {reference['cell']}"
