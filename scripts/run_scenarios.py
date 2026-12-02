"""Run the sixteen scenarios of the project plan and print what each one checks.

    python3 scripts/run_scenarios.py            a table, then the details of any check that failed
    python3 scripts/run_scenarios.py --markdown the table as Markdown
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.chdir(ROOT)
os.environ.pop("UNDERWRITING_COMPANY_KNOWLEDGE", None)

from scenarios import run_all  # noqa: E402


def main() -> None:
    results = run_all()
    markdown = "--markdown" in sys.argv
    if markdown:
        print("| ID | Scenario | What it shows | Checks | Result |")
        print("| --- | --- | --- | --- | --- |")
    failed = 0
    for scenario, checks in results:
        passed = sum(1 for item in checks if item.ok)
        verdict = "PASS" if passed == len(checks) else "FAIL"
        failed += verdict == "FAIL"
        if markdown:
            print(f"| {scenario.scenario_id} | {scenario.title} | {scenario.shows} | {passed}/{len(checks)} | {verdict} |")
        else:
            print(f"{scenario.scenario_id:7} {verdict}  {passed:2}/{len(checks):<2}  {scenario.title}")
    if not markdown:
        for scenario, checks in results:
            for item in checks:
                if not item.ok:
                    print(f"  {scenario.scenario_id}: {item.name}: expected {item.expected}, got {item.actual}")
        print(f"\n{len(results) - failed} of {len(results)} scenarios pass.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
