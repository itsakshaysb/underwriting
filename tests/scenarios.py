"""The sixteen scenarios of the project plan, each a fictional submission with a known expected result.

Every name, address, and value is invented. Each expectation is worked out by hand from the tariff, and the
arithmetic is written beside it. Where the right result is uncertainty, the scenario expects the uncertainty:
a conflict kept, a field flagged, a premium not given.

The company rules used are the fictional sample in underwriting/knowledge_base/sample/.
"""

import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from realistic import submissions
from samples import build_pdf
from underwriting.models import DocumentType, PolicyType
from underwriting.store import CaseStore

UNSET = object()


@dataclass(frozen=True)
class Expect:
    status: str | None = None
    total: object = UNSET
    regime: str | None = None
    referrals: tuple[str, ...] = ()
    no_referrals: tuple[str, ...] = ()
    rules: dict[str, str] = field(default_factory=dict)
    facts: dict[str, str] = field(default_factory=dict)
    classification: str | None = None
    missing: tuple[str, ...] = ()
    documents: dict[str, str] = field(default_factory=dict)
    authority: object = UNSET


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    title: str
    shows: str
    policy_type: str
    documents: tuple[tuple[str, str, bytes], ...]
    manual: dict[str, str]
    expect: Expect


@dataclass(frozen=True)
class Check:
    name: str
    expected: str
    actual: str
    ok: bool


def labelled(*lines: str) -> bytes:
    return build_pdf(["\n".join(lines)])


def _realistic(fragment: str):
    return next(item for item in submissions() if fragment in item.name)


def scenarios() -> tuple[Scenario, ...]:
    tower = _realistic("residential tower: tariff proposal form (Word)")
    compressors = _realistic("air compressor station: tariff proposal form (Word)")
    transformers = _realistic("transformers")
    return (
        Scenario(
            "CAR-01",
            "Simple CAR project",
            "A complete building submission rated from the schedule, with the earthquake line and third-party cover.",
            "CAR",
            (
                (
                    "proposal.pdf",
                    "PROPOSAL",
                    labelled(
                        "Proposal form",
                        "Insured: Fictional Homes Pvt Ltd",
                        "Project description: RCC apartment block, ground plus 7 storeys",
                        "Project location: Plot 3, Civic Road, Ranchi 834001",
                        "Risk code: 014043",
                        "Sum insured: INR 80000000",
                        "Contract value: INR 80000000",
                        "Civil works value: INR 72000000",
                        "Project duration: 12 months",
                        "Nature of occupancy: Non-industrial",
                        "Third party liability: INR 5000000",
                    ),
                ),
            ),
            {"location_in_india": "YES"},
            Expect(
                status="REFERRAL_TRIGGERS_PRESENT",
                # Row 014043 for 12 months: 2.00 + 0.03 × 9 = 2.27 per mille. 8,00,00,000 × 2.27 / 1000 = 1,81,600.
                # Earthquake Zone IV (pincode 834001), non-industrial: 8,00,00,000 × 0.05 / 1000 = 4,000.
                # Third party 50,00,000 × 2.27 / 1000 = 11,350. Total 1,96,950.
                total="196950",
                regime="STANDARD",
                classification="CONSISTENT",
                rules={"car_basic_rate_schedule": "SUCCESS", "car_earthquake_additional_rate": "SUCCESS", "car_aog_excess": "SUCCESS"},
                authority="Underwriter",
                no_referrals=("FACT_CONFLICT", "PREMIUM_NOT_RATED"),
            ),
        ),
        Scenario(
            "CAR-02",
            "Complex CAR infrastructure project",
            "A river bridge above Rs 100 crore: the large-project annex, annex extras, and a company referral.",
            "CAR",
            (
                (
                    "contract.pdf",
                    "CONTRACT",
                    labelled(
                        "Contract Agreement",
                        "Insured: Fictional Bridges JV",
                        "Project description: Six lane bridge across a river, with approach viaducts",
                        "Project location: Riverside, Patna 800001",
                        "Sum insured: INR 2500000000",
                        "Contract value: INR 2500000000",
                        "Civil works value: INR 2400000000",
                        "Project duration: 30 months",
                        "Nature of occupancy: Non-industrial",
                        "Third party liability: INR 100000000",
                        "Debris removal limit: INR 200000000",
                    ),
                ),
            ),
            {"tariff_risk_code": "CAR-049", "location_in_india": "YES", "excess_multiple": "1", "erected_value": "2500000000"},
            Expect(
                status="REFERRAL_TRIGGERS_PRESENT",
                # Row CAR-049 for 30 months: 6.00 + 0.10 × 27 = 8.70. Volume discount 10% (Rs 250 crore): 7.83.
                # Excess at the minimum: no further discount. 2,50,00,00,000 × 7.83 / 1000 = 1,95,75,000.
                # Annex extras: debris Rs 20 crore, group B 0.10; third party Rs 10 crore, group A 0.05.
                # 2,50,00,00,000 × 0.15 / 1000 = 3,75,000. Total 1,99,50,000.
                total="19950000",
                regime="LARGE_PROJECT",
                referrals=("COMPANY_RISK_TO_BE_REFERRED",),
                rules={"car_large_project_net_rate": "SUCCESS", "car_tpl_limit": "SUCCESS"},
                authority="Head of Engineering Underwriting",
            ),
        ),
        Scenario(
            "MIX-01",
            "Ambiguous CAR/EAR project",
            "Opened as EAR, with civil works over half the contract value: the CAR jurisdiction clause disagrees.",
            "EAR",
            (
                (
                    "rfq.pdf",
                    "RFQ",
                    labelled(
                        "Request for quotation",
                        "Insured: Fictional Water Board",
                        "Project description: Water treatment plant with civil structures and pump erection",
                        "Contract value: INR 100000000",
                        "Civil works value: INR 60000000",
                    ),
                ),
            ),
            {},
            Expect(
                classification="DISCREPANCY",
                referrals=("POLICY_TYPE_DISCREPANCY",),
                status="INFORMATION_INCOMPLETE",
                total=None,
            ),
        ),
        Scenario(
            "EAR-01",
            "Simple EAR machinery erection",
            "The EAR tariff proposal form, read question by question, and three entered values.",
            "EAR",
            compressors.documents,
            {"tariff_risk_code": "010102", "location_in_india": "YES", "earthquake_occupancy": "INDUSTRIAL"},
            Expect(
                # Air Compressors, 14 months with 2 months of testing: 2.25 + 0.05 × 10 + 0.025 × 2 + 0.30 × 1 = 3.10.
                # Basic 18,00,00,000 × 3.10 / 1000 = 5,58,000. Debris 25,00,000 × 3.10 / 1000 = 7,750.
                # Third party 50,00,000 × 3.10 / 1000 = 15,500. Surrounding 2,00,00,000 × 1.55 / 1000 = 31,000.
                # Earthquake beyond 12 months is not calculated by default. Total 6,12,250.
                total="612250",
                regime="STANDARD",
                facts={"erected_value": "EXTRACTED", "testing_period": "EXTRACTED", "customs_duty": "EXTRACTED"},
                rules={"ear_basic_rate_schedule": "SUCCESS", "ear_earthquake_additional_premium": "NEEDS_REVIEW"},
                authority="Underwriter",
            ),
        ),
        Scenario(
            "EAR-02",
            "Complex EAR industrial installation",
            "A 120 MW gas turbine: a high schedule rate, extra testing, and a company referral.",
            "EAR",
            (
                (
                    "proposal.pdf",
                    "PROPOSAL",
                    labelled(
                        "Proposal form",
                        "Insured: Fictional Power Ltd",
                        "Project description: Erection of a 120 MW gas turbine with generator and auxiliaries",
                        "Project location: Works site, Jamshedpur 831001",
                        "Risk code: 073310",
                        "Sum insured: INR 800000000",
                        "Project duration: 12 months",
                        "Testing period: 3 months",
                        "Nature of occupancy: Industrial",
                    ),
                ),
            ),
            {"location_in_india": "YES"},
            Expect(
                # Row 073310: 3.75 / 0.10 / 0.10 / 0.50. 12 months, 3 of testing: 3.75 + 0.10 × 10 + 0.50 × 2 = 5.75.
                # Basic 80,00,00,000 × 5.75 / 1000 = 46,00,000. Earthquake Zone IV industrial: 80,00,00,000 × 0.05 / 1000 = 40,000.
                total="4640000",
                referrals=("COMPANY_RISK_TO_BE_REFERRED",),
                authority="Senior Underwriter",
                rules={"ear_aog_excess": "SUCCESS"},
            ),
        ),
        Scenario(
            "EAR-03",
            "EAR with testing and maintenance complexity",
            "A testing period given in days and a maintenance period: flagged, and no basic premium is made up.",
            "EAR",
            (
                (
                    "proposal.pdf",
                    "PROPOSAL",
                    labelled(
                        "Proposal form",
                        "Insured: Fictional Chemicals Ltd",
                        "Project description: Erection of a chemical process plant",
                        "Project location: Estate Road, Ranchi 835205",
                        "Risk code: 010102",
                        "Sum insured: INR 30000000",
                        "Project duration: 10 months",
                        "Testing period: 45 days",
                        "Maintenance period: 12 months",
                        "Nature of occupancy: Industrial",
                    ),
                ),
            ),
            {"location_in_india": "YES"},
            Expect(
                status="INFORMATION_INCOMPLETE",
                total=None,
                rules={"ear_basic_rate_schedule": "NEEDS_REVIEW", "ear_extension_period_rate": "NEEDS_REVIEW"},
                referrals=("TARIFF_RULE_REVIEW", "PREMIUM_NOT_RATED"),
            ),
        ),
        Scenario(
            "INC-01",
            "Incomplete submission",
            "Two facts only. Nothing is guessed: the missing items are listed and no premium is given.",
            "CAR",
            (("note.pdf", "OTHER", labelled("Insured: Fictional Builders", "Project description: Office building")),),
            {},
            Expect(
                status="INFORMATION_INCOMPLETE",
                total=None,
                regime="UNKNOWN",
                missing=("Sum insured", "Policy period", "Rate schedule row", "Earthquake zone or site pincode"),
                facts={"sum_insured": "NOT_PROVIDED", "contract_value": "NOT_PROVIDED"},
            ),
        ),
        Scenario(
            "CON-01",
            "Conflicting sum insured",
            "The proposal form and the broker sheet give different sums insured. Both are kept; neither is chosen.",
            "EAR",
            transformers.documents,
            {"tariff_risk_code": "180905", "location_in_india": "YES"},
            Expect(
                facts={"sum_insured": "CONFLICT"},
                referrals=("FACT_CONFLICT", "INPUT_NOT_USED"),
                total=None,
                rules={"ear_basic_rate_schedule": "NEEDS_REVIEW"},
            ),
        ),
        Scenario(
            "CON-02",
            "Conflicting contract value",
            "Two documents give different contract values. The policy type check cannot be made and says so.",
            "CAR",
            (
                ("contract.pdf", "CONTRACT", labelled("Contract Agreement", "Contract value: INR 450000000", "Civil works value: INR 400000000")),
                ("rfq.pdf", "RFQ", labelled("Request for quotation", "Contract value: INR 455000000")),
            ),
            {},
            Expect(facts={"contract_value": "CONFLICT"}, classification="UNKNOWN", referrals=("FACT_CONFLICT",)),
        ),
        Scenario(
            "EQ-01",
            "Missing earthquake zone",
            "No zone and no pincode: the earthquake line is not rated and the gap is listed.",
            "EAR",
            (
                (
                    "proposal.pdf",
                    "PROPOSAL",
                    labelled(
                        "Proposal form",
                        "Insured: Fictional Gases Ltd",
                        "Project description: Erection of air compressors",
                        "Risk code: 010102",
                        "Sum insured: INR 20000000",
                        "Project duration: 12 months",
                        "Testing period: 1 month",
                        "Nature of occupancy: Industrial",
                    ),
                ),
            ),
            {"location_in_india": "YES"},
            Expect(
                status="INFORMATION_INCOMPLETE",
                # 12 months with 1 month of testing: 2.25 + 0.05 × 10 = 2.75. 2,00,00,000 × 2.75 / 1000 = 55,000.
                total="55000",
                missing=("Earthquake zone or site pincode",),
                rules={"ear_earthquake_additional_premium": "MISSING_INPUT"},
            ),
        ),
        Scenario(
            "TST-01",
            "Missing testing period",
            "An EAR submission without a testing period: the basic rate needs it, so no premium is given.",
            "EAR",
            (
                (
                    "proposal.pdf",
                    "PROPOSAL",
                    labelled(
                        "Proposal form",
                        "Insured: Fictional Gases Ltd",
                        "Project description: Erection of air compressors",
                        "Project location: Estate Road, Ranchi 835205",
                        "Risk code: 010102",
                        "Sum insured: INR 20000000",
                        "Project duration: 12 months",
                        "Nature of occupancy: Industrial",
                    ),
                ),
            ),
            {"location_in_india": "YES"},
            Expect(
                status="INFORMATION_INCOMPLETE",
                total=None,
                missing=("Testing period",),
                rules={"ear_basic_rate_schedule": "MISSING_INPUT"},
            ),
        ),
        Scenario(
            "ADD-01",
            "Unsupported extension request",
            "Deliberate damage, which the reference list does not give, and a cover it does not list at all.",
            "EAR",
            (
                (
                    "rfq.pdf",
                    "RFQ",
                    labelled(
                        "Request for quotation",
                        "Insured: Fictional Gases Ltd",
                        "Risk code: 010102",
                        "Sum insured: INR 20000000",
                        "Project duration: 12 months",
                        "Testing period: 1 month",
                        "Requested covers: Deliberate damage, Marine delay, 50/50 clause",
                    ),
                ),
            ),
            {"location_in_india": "YES", "pincode": "835205", "earthquake_occupancy": "INDUSTRIAL"},
            Expect(referrals=("ADDON_NOT_GENERALLY_GIVEN", "ADDON_NO_REFERENCE_POSITION")),
        ),
        Scenario(
            "TAR-01",
            "Unverified tariff provision",
            "A schedule row that prints no rate, and provisions the engine records but does not price.",
            "EAR",
            (
                (
                    "proposal.pdf",
                    "PROPOSAL",
                    labelled(
                        "Proposal form",
                        "Insured: Fictional Power Ltd",
                        "Project description: Gas turbine above 500 MW",
                        "Risk code: 073310D",
                        "Sum insured: INR 900000000",
                        "Project duration: 12 months",
                        "Testing period: 2 months",
                        "Nature of occupancy: Industrial",
                    ),
                ),
            ),
            {"location_in_india": "YES", "pincode": "831001"},
            Expect(
                total=None,
                rules={
                    "ear_basic_rate_schedule": "NEEDS_REVIEW",
                    "ear_storage_rate": "NEEDS_REVIEW",
                    "ear_earthquake_first_loss": "NEEDS_REVIEW",
                    "ear_marine_duty": "NOT_IMPLEMENTED",
                },
                referrals=("SCHEDULE_ROW", "PREMIUM_NOT_RATED"),
            ),
        ),
        Scenario(
            "BIG-01",
            "Large-value referral case",
            "A tunnel below water above the sample treaty capacity: five company limits are crossed.",
            "CAR",
            (
                (
                    "contract.pdf",
                    "CONTRACT",
                    labelled(
                        "Contract Agreement",
                        "Insured: Fictional Tunnels JV",
                        "Project description: Twin tube road tunnel below a river",
                        "Project location: Riverside crossing, Kolkata 700001",
                        "Sum insured: INR 6200000000",
                        "Contract value: INR 6200000000",
                        "Civil works value: INR 6000000000",
                        "Project duration: 54 months",
                        "Nature of occupancy: Non-industrial",
                        "Third party liability: INR 150000000",
                    ),
                ),
            ),
            {"tariff_risk_code": "CAR-059", "location_in_india": "YES", "excess_multiple": "1"},
            Expect(
                # Row CAR-059 for 54 months: 10.00 + 0.10 × 51 = 15.10. Volume discount 15% (Rs 620 crore): 12.835.
                # 6,20,00,00,000 × 12.835 / 1000 = 7,95,77,000. Third party Rs 15 crore, group B 0.10:
                # 6,20,00,00,000 × 0.10 / 1000 = 6,20,000. Total 8,01,97,000.
                total="80197000",
                regime="LARGE_PROJECT",
                authority=None,
                referrals=(
                    "COMPANY_ABOVE_TREATY_CAPACITY",
                    "COMPANY_ABOVE_EVERY_AUTHORITY",
                    "COMPANY_RISK_EXCLUDED_FROM_TREATY",
                    "COMPANY_PERIOD_ABOVE_TREATY",
                    "COMPANY_THIRD_PARTY_ABOVE_TREATY",
                ),
            ),
        ),
        Scenario(
            "DOC-01",
            "Corrupt document",
            "A file that starts like a PDF and is not one: stored, reported as failed, and never read.",
            "CAR",
            (("broken.pdf", "PROPOSAL", b"%PDF-1.4\nthis is not a real PDF body"),),
            {},
            Expect(
                documents={"broken.pdf": "EXTRACTION_FAILED"},
                referrals=("DOCUMENT_NOT_READ",),
                status="INFORMATION_INCOMPLETE",
                total=None,
            ),
        ),
        Scenario(
            "DOC-02",
            "Multiple-document submission",
            "A Word proposal form, a PDF request letter, and an Excel bill of quantities on one case.",
            "CAR",
            tower.documents,
            {
                "tariff_risk_code": "014043",
                "location_in_india": "YES",
                "earthquake_occupancy": "NON_INDUSTRIAL",
                "civil_works_value": "400000000",
                "excess_multiple": "2",
            },
            Expect(
                # Row 014043 for 24 months: 2.00 + 0.03 × 21 = 2.63. Basic 48,00,00,000 × 2.63 / 1000 = 12,62,400.
                # Debris 50,00,000 × 2.63 / 1000 = 13,150. Surrounding 1,00,00,000 × 1.315 / 1000 = 13,150.
                # Less 5% for twice the excess: 11,99,280 + 12,492.5 + 12,492.5 = 12,24,265.
                total="1224265",
                documents={"proposal_form.docx": "PARSED", "request_letter.pdf": "PARSED", "bill_of_quantities.xlsx": "PARSED"},
                classification="CONSISTENT",
                facts={"contract_value": "EXTRACTED", "sum_insured": "EXTRACTED", "pincode": "EXTRACTED"},
            ),
        ),
    )


def run(scenario: Scenario, root: Path) -> list[Check]:
    store = CaseStore(root)
    case = store.create_case(PolicyType(scenario.policy_type))
    for filename, kind, data in scenario.documents:
        store.add_document(case.case_id, filename, DocumentType(kind), data)
    if scenario.manual:
        errors = store.set_manual(case.case_id, scenario.manual)
        assert not errors, errors
    summary = store.run_underwriting(case.case_id)
    analysis = store.get_analysis(case.case_id)
    expect = scenario.expect
    checks: list[Check] = []

    def check(name: str, expected, actual) -> None:
        checks.append(Check(name, str(expected), str(actual), expected == actual))

    if expect.status is not None:
        check("summary status", expect.status, summary.status)
    if expect.total is not UNSET:
        check("indicative total", expect.total, summary.premium.total)
    if expect.regime is not None:
        check("rating basis", expect.regime, summary.premium.regime)
    if expect.classification is not None:
        check("policy type check", expect.classification, summary.classification.status)
    if expect.authority is not UNSET:
        check("authority level", expect.authority, summary.company.authority_level if summary.company else None)
    codes = {reason.code for reason in summary.referral.reasons}
    for code in expect.referrals:
        check(f"referral {code}", True, code in codes)
    for code in expect.no_referrals:
        check(f"no referral {code}", False, code in codes)
    outcomes = {item.rule_id: item.status for item in summary.tariff.results}
    for rule_id, status in expect.rules.items():
        check(f"rule {rule_id}", status, outcomes.get(rule_id))
    for name, status in expect.facts.items():
        check(f"fact {name}", status, getattr(analysis.risk, name).status.value)
    for label in expect.missing:
        check(f"missing {label}", True, label in summary.missing_information)
    parsed = {item.filename: item.parse_status.value for item in analysis.documents}
    for filename, status in expect.documents.items():
        check(f"document {filename}", status, parsed.get(filename))
    # Every scenario: no premium line rated from a rule that is not verified.
    for line in summary.premium.lines:
        outcome = next((item for item in summary.tariff.results if item.rule_id == line.rule_id), None)
        if line.included and outcome is not None:
            check(f"line {line.rule_id} rests on a verified rule", "VERIFIED", outcome.verification_status)
    return checks


def run_all() -> list[tuple[Scenario, list[Check]]]:
    results = []
    for scenario in scenarios():
        with tempfile.TemporaryDirectory() as raw:
            results.append((scenario, run(scenario, Path(raw))))
    return results
