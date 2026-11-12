"""Put the results of every stage into one underwriting summary. It reports; a person decides."""

from dataclasses import dataclass
from datetime import datetime, timezone

from underwriting.addon_engine.engine import AddOnResult, assess_addons
from underwriting.agents.commentary import Commentary, Commentator, commentary_for
from underwriting.chair.checklist import DocumentChecklist, check_documents
from underwriting.chair.premium import PremiumSummary, summarise_premium
from underwriting.classifier.policy import PolicyClassification, classify_policy
from underwriting.document_intelligence.models import CaseAnalysis, FieldStatus
from underwriting.exposure_engine.exposure import Exposure, analyse_exposures
from underwriting.exposure_engine.zones import ZoneResolution, apply_zone, resolve_zone
from underwriting.knowledge_base.company_rules import CompanyCheck, check_company_rules
from underwriting.knowledge_base.guidance import GuidanceResult, retrieve_guidance
from underwriting.manual_inputs import apply_manual
from underwriting.models import Case
from underwriting.referral.assessment import ReferralAssessment, assess_referral
from underwriting.tariff_engine.engine import evaluate
from underwriting.tariff_engine.models import EvaluationInputs, TariffRun
from underwriting.tariff_engine.structured import inputs_from_risk

DECISION_NOTE = (
    "This summary does not accept, decline, or price the risk. It sets out what the documents and the tariff "
    "establish, and what is still open, for an underwriter to decide."
)
_KEY_FIELDS = {
    "CAR": (
        ("insured", "Insured", None),
        ("project_location", "Project location", None),
        ("sum_insured", "Sum insured", "sum_insured"),
        ("project_duration", "Policy period", "project_months"),
        ("tariff_risk_code", "Rate schedule row", "tariff_risk_code"),
        ("contract_value", "Contract value", "contract_value"),
        ("civil_works_value", "Civil works value", "civil_works_value"),
        ("earthquake_occupancy", "Earthquake occupancy", "earthquake_occupancy"),
    ),
    "EAR": (
        ("insured", "Insured", None),
        ("project_location", "Project location", None),
        ("sum_insured", "Sum insured", "sum_insured"),
        ("project_duration", "Policy period", "project_months"),
        ("testing_period", "Testing period", "testing_months"),
        ("tariff_risk_code", "Rate schedule row", "tariff_risk_code"),
        ("earthquake_occupancy", "Earthquake occupancy", "earthquake_occupancy"),
    ),
}


def build_inputs(analysis: CaseAnalysis, manual: dict[str, str]) -> tuple[EvaluationInputs, ZoneResolution]:
    """Tariff inputs for a case: extracted facts, then the zone settled, then what the underwriter entered."""
    inputs = inputs_from_risk(analysis.risk)
    zone = resolve_zone(analysis.risk, manual)
    apply_zone(inputs, zone)
    apply_manual(inputs, manual)
    if "earthquake_zone" in manual:
        inputs.earthquake_zone = manual["earthquake_zone"]
    return inputs, zone


@dataclass(frozen=True)
class UnderwritingSummary:
    case_id: str
    policy_type: str
    generated_at: datetime
    status: str
    classification: PolicyClassification
    zone: ZoneResolution
    exposures: tuple[Exposure, ...]
    tariff: TariffRun
    premium: PremiumSummary
    addons: AddOnResult
    checklist: DocumentChecklist
    missing_information: tuple[str, ...]
    referral: ReferralAssessment
    commentary: Commentary
    guidance: GuidanceResult | None = None
    company: CompanyCheck | None = None

    def as_dict(self) -> dict:
        body = self._core()
        body["ai_commentary"] = self.commentary.as_dict()
        return body

    def _core(self) -> dict:
        return {
            "case_id": self.case_id,
            "policy_type": self.policy_type,
            "generated_at": self.generated_at.isoformat(timespec="seconds"),
            "status": self.status,
            "decision_note": DECISION_NOTE,
            "classification": self.classification.as_dict(),
            "earthquake_zone": self.zone.as_dict(),
            "exposures": [item.as_dict() for item in self.exposures],
            "premium": self.premium.as_dict(),
            "add_ons": self.addons.as_dict(),
            "document_checklist": self.checklist.as_dict(),
            "missing_information": list(self.missing_information),
            "referral": self.referral.as_dict(),
            "company_rules": self.company.as_dict() if self.company else None,
            "guidance": self.guidance.as_dict() if self.guidance else None,
            "tariff": self.tariff.as_dict(),
        }


def build_summary(
    case: Case,
    analysis: CaseAnalysis,
    manual: dict[str, str],
    commentator: Commentator | None = None,
) -> UnderwritingSummary:
    policy = case.policy_type.value
    inputs, zone = build_inputs(analysis, manual)
    run = evaluate(policy, inputs, case_id=case.case_id)
    classification = classify_policy(policy, inputs)
    exposures = analyse_exposures(policy, analysis.risk, inputs, zone)
    addons = assess_addons(policy, analysis.risk, inputs)
    premium = summarise_premium(run, inputs, addons)
    checklist = check_documents(case)
    missing = _missing(policy, analysis, manual, zone)
    company = check_company_rules(policy, inputs)
    guidance = retrieve_guidance(policy, analysis.risk, inputs, exposures, addons)
    referral = assess_referral(
        analysis, inputs, classification, zone, exposures, run, addons, premium, checklist, company
    )
    if missing or not premium.basic_premium_rated:
        status = "INFORMATION_INCOMPLETE"
    elif referral.reasons:
        status = "REFERRAL_TRIGGERS_PRESENT"
    else:
        status = "READY_FOR_UNDERWRITER_REVIEW"
    draft = UnderwritingSummary(
        case_id=case.case_id,
        policy_type=policy,
        generated_at=datetime.now(timezone.utc),
        status=status,
        classification=classification,
        zone=zone,
        exposures=exposures,
        tariff=run,
        premium=premium,
        addons=addons,
        checklist=checklist,
        missing_information=missing,
        referral=referral,
        commentary=Commentary("NOT_REQUESTED", None, None, ""),
        guidance=guidance,
        company=company,
    )
    commentary = commentary_for(draft._core(), commentator)
    return UnderwritingSummary(**{**draft.__dict__, "commentary": commentary})


def _missing(policy: str, analysis: CaseAnalysis, manual: dict[str, str], zone: ZoneResolution) -> tuple[str, ...]:
    missing = []
    for name, label, manual_name in _KEY_FIELDS[policy]:
        fact = getattr(analysis.risk, name)
        if fact.status is not FieldStatus.NOT_PROVIDED:
            continue
        if manual_name is not None and manual_name in manual:
            continue
        missing.append(label)
    if zone.zone is None and zone.status != "CONFLICT":
        missing.append("Earthquake zone or site pincode")
    if "location_in_india" not in manual:
        missing.append("Confirmation that the risk is located in India")
    return tuple(missing)
