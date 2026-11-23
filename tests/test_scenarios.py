"""The sixteen scenarios of the project plan, each against its hand-worked expected result."""

import pytest

from scenarios import run, scenarios


@pytest.mark.parametrize("scenario", scenarios(), ids=lambda item: item.scenario_id)
def test_scenario(scenario, tmp_path, monkeypatch):
    monkeypatch.delenv("UNDERWRITING_COMPANY_KNOWLEDGE", raising=False)
    checks = run(scenario, tmp_path)
    assert checks
    failed = [f"{item.name}: expected {item.expected}, got {item.actual}" for item in checks if not item.ok]
    assert failed == []


def test_there_are_sixteen_scenarios_with_distinct_ids():
    ids = [item.scenario_id for item in scenarios()]
    assert len(ids) == 16
    assert len(set(ids)) == 16
