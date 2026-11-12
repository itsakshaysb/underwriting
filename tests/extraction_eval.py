"""Measure document reading against the fictional submissions in realistic.py."""

import tempfile
from dataclasses import dataclass
from pathlib import Path

from realistic import Submission, submissions
from underwriting.document_intelligence.models import FIELD_LABELS, FieldStatus
from underwriting.document_intelligence.values import format_value
from underwriting.models import DocumentType, PolicyType
from underwriting.store import CaseStore

CORRECT = "CORRECT"
MISSED = "MISSED"
FLAGGED = "FLAGGED"
WRONG = "WRONG"
UNEXPECTED = "UNEXPECTED"
UNREAD = "UNREAD"
_LABELS = dict(FIELD_LABELS)


@dataclass(frozen=True)
class FieldResult:
    submission: str
    field: str
    outcome: str
    expected: str
    found: str


def analyse(submission: Submission, root: Path):
    store = CaseStore(root)
    case = store.create_case(PolicyType(submission.policy_type))
    for filename, kind, data in submission.documents:
        store.add_document(case.case_id, filename, DocumentType(kind), data)
    return store, case.case_id, store.analyze(case.case_id)


def evaluate(submission: Submission) -> list[FieldResult]:
    with tempfile.TemporaryDirectory() as raw:
        _store, _case_id, analysis = analyse(submission, Path(raw))
    results = []
    for name, expected in submission.expected.items():
        fact = getattr(analysis.risk, name)
        shown = format_value(fact.value) if fact.value is not None else fact.status.value
        wanted = expected if isinstance(expected, str) else format_value(expected)
        if fact.status is FieldStatus.NOT_PROVIDED:
            outcome = MISSED
        elif fact.status is not FieldStatus.EXTRACTED:
            outcome = FLAGGED
        elif isinstance(expected, str):
            outcome = CORRECT if expected.casefold() in shown.casefold() else WRONG
        else:
            outcome = CORRECT if fact.value == expected else WRONG
        results.append(FieldResult(submission.name, name, outcome, wanted, shown))
    for name in submission.expected_conflicts:
        fact = getattr(analysis.risk, name)
        if fact.status is FieldStatus.CONFLICT:
            outcome = CORRECT
        elif fact.status is FieldStatus.NOT_PROVIDED:
            outcome = MISSED
        elif fact.status is FieldStatus.EXTRACTED:
            outcome = WRONG
        else:
            outcome = FLAGGED
        shown = format_value(fact.value) if fact.value is not None else fact.status.value
        results.append(FieldResult(submission.name, name, outcome, "CONFLICT kept", shown))
    for name in submission.expected_flags:
        fact = getattr(analysis.risk, name)
        shown = format_value(fact.value) if fact.value is not None else fact.status.value
        if fact.status is FieldStatus.NEEDS_REVIEW:
            outcome = CORRECT
        elif fact.status is FieldStatus.NOT_PROVIDED:
            outcome = MISSED
        elif fact.status is FieldStatus.EXTRACTED:
            outcome = WRONG
        else:
            outcome = FLAGGED
        results.append(FieldResult(submission.name, name, outcome, "flagged for a person", shown))
    for name in submission.known_unread:
        fact = getattr(analysis.risk, name)
        shown = format_value(fact.value) if fact.value is not None else fact.status.value
        outcome = UNREAD if fact.status is FieldStatus.NOT_PROVIDED else FLAGGED
        if fact.status is FieldStatus.EXTRACTED:
            outcome = UNEXPECTED
        results.append(FieldResult(submission.name, name, outcome, "a value a person would read", shown))
    for name in submission.must_stay_empty:
        fact = getattr(analysis.risk, name)
        if fact.status is FieldStatus.NOT_PROVIDED:
            continue
        outcome = UNEXPECTED if fact.status is FieldStatus.EXTRACTED else FLAGGED
        shown = format_value(fact.value) if fact.value is not None else fact.status.value
        results.append(FieldResult(submission.name, name, outcome, "nothing", shown))
    return results


def evaluate_all() -> list[FieldResult]:
    return [result for submission in submissions() for result in evaluate(submission)]


def tally(results: list[FieldResult]) -> dict[str, int]:
    counts = {CORRECT: 0, MISSED: 0, FLAGGED: 0, WRONG: 0, UNEXPECTED: 0, UNREAD: 0}
    for result in results:
        counts[result.outcome] += 1
    return counts


def report(results: list[FieldResult]) -> str:
    lines = []
    current = None
    for result in results:
        if result.submission != current:
            current = result.submission
            lines.append("")
            lines.append(current)
        label = _LABELS.get(result.field, result.field)
        lines.append(f"  {result.outcome:10} {label:28} expected {result.expected[:44]:44} found {result.found[:60]}")
    counts = tally(results)
    total = sum(counts.values())
    lines.append("")
    lines.append(f"{total} checks: " + ", ".join(f"{name.lower()} {count}" for name, count in counts.items()))
    return "\n".join(lines)
