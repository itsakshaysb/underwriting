"""Fill data/ with fictional demonstration cases, so the dashboard and every screen have something to show.

    python3 scripts/seed_demo.py           refuses if data/ already holds cases
    python3 scripts/seed_demo.py --reset   deletes data/ first

Every name, address, and value is invented. Then start the application with: python3 -m underwriting
"""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from realistic import submissions  # noqa: E402
from samples import build_pdf  # noqa: E402

from underwriting.models import DocumentType, PolicyType  # noqa: E402
from underwriting.store import CaseStore  # noqa: E402

INSPECTION = "\n".join(
    [
        "Site inspection report",
        "Prepared for Eastbrook Gases Ltd, Industrial Area Phase II, Ranchi.",
        "The compressor house foundation rests on filled ground of about 2 metres.",
        "The nearest fire hydrant is 400 metres from the storage yard.",
        "Storm water from the access road drains towards the storage yard.",
        "Two of the four compressors are stored in the open under tarpaulin.",
    ]
)
TUNNEL = "\n".join(
    [
        "Contract Agreement",
        "Insured: Deepwater Tunnels Joint Venture",
        "Project description: Twin tube road tunnel below a river, with approach ramps",
        "Project location: Riverside crossing, Kolkata 700001",
        "Sum insured: INR 6200000000",
        "Contract value: INR 6200000000",
        "Civil works value: INR 6000000000",
        "Project duration: 54 months",
        "Nature of occupancy: Non-industrial",
        "Third party liability: INR 150000000",
    ]
)


def _submission(fragment: str):
    return next(item for item in submissions() if fragment in item.name)


def _open(store: CaseStore, policy: PolicyType, documents) -> str:
    case = store.create_case(policy)
    for filename, kind, data in documents:
        store.add_document(case.case_id, filename, DocumentType(kind), data)
    return case.case_id


def seed(root: Path) -> list[tuple[str, str, str]]:
    store = CaseStore(root)
    made = []

    compressors = _submission("air compressor station")
    case_id = _open(
        store,
        PolicyType.EAR,
        list(compressors.documents) + [("site_inspection.pdf", "RISK_INSPECTION", build_pdf([INSPECTION]))],
    )
    store.set_details(case_id, {"project_name": "Air compressor station", "broker": "Fictional Brokers", "received_on": "2026-11-02", "assigned_reviewer": "A. Underwriter"})
    store.set_manual(case_id, {"tariff_risk_code": "010102", "location_in_india": "YES", "earthquake_occupancy": "INDUSTRIAL"})
    made.append((case_id, "EAR air compressor station, with an inspection report", store.run_underwriting(case_id).status))

    tower = _submission("residential tower")
    case_id = _open(store, PolicyType.CAR, tower.documents)
    store.set_details(case_id, {"project_name": "Harmu residential tower", "broker": "Fictional Brokers", "received_on": "2026-11-03", "assigned_reviewer": "Demo Underwriter"})
    store.set_manual(
        case_id,
        {
            "tariff_risk_code": "014043",
            "location_in_india": "YES",
            "earthquake_occupancy": "NON_INDUSTRIAL",
            "civil_works_value": "400000000",
            "excess_multiple": "2",
        },
    )
    status = store.run_underwriting(case_id).status
    store.record_decision(case_id, "PROCEED_TO_QUOTE", "Demo Underwriter", "Terms as per tariff, with twice the minimum excess.")
    made.append((case_id, "CAR residential tower, decision recorded", status))

    transformers = _submission("transformers")
    case_id = _open(store, PolicyType.EAR, transformers.documents)
    store.set_details(case_id, {"project_name": "220 kV substation transformers", "received_on": "2026-11-05", "assigned_reviewer": "A. Underwriter"})
    store.set_manual(case_id, {"tariff_risk_code": "180905", "location_in_india": "YES"})
    made.append((case_id, "EAR transformers, two documents disagree on the sum insured", store.run_underwriting(case_id).status))

    case_id = _open(store, PolicyType.CAR, [("contract.pdf", "CONTRACT", build_pdf([TUNNEL]))])
    store.set_details(case_id, {"project_name": "River crossing tunnel", "broker": "Fictional Brokers", "received_on": "2026-11-06", "assigned_reviewer": "B. Senior Underwriter"})
    store.set_manual(case_id, {"tariff_risk_code": "CAR-059", "location_in_india": "YES", "excess_multiple": "1"})
    made.append((case_id, "CAR tunnel below water, above the sample treaty capacity", store.run_underwriting(case_id).status))

    letter = _submission("request letter only")
    case_id = _open(store, PolicyType.EAR, letter.documents)
    store.set_details(case_id, {"project_name": "Captive gas turbine plant", "received_on": "2026-11-09"})
    made.append((case_id, "EAR request letter only, facts in prose", store.run_underwriting(case_id).status))
    return made


def main() -> None:
    root = Path("data")
    if "--reset" in sys.argv and root.exists():
        shutil.rmtree(root)
    if (root / "cases.json").is_file() and CaseStore(root).list_cases():
        raise SystemExit("data/ already holds cases. Run with --reset to delete them first.")
    for case_id, what, status in seed(root):
        print(f"{case_id[:8]}  {status:28}  {what}")
    print("\nStart the application with: python3 -m underwriting")
    print("Open a case and choose Run underwriting to see its summary.")


if __name__ == "__main__":
    main()
