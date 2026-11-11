"""Print how much of the fictional realistic submissions the document reader gets right.

    python3 scripts/evaluate_extraction.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from extraction_eval import evaluate_all, report  # noqa: E402

if __name__ == "__main__":
    print(report(evaluate_all()))
