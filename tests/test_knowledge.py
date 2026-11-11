"""The derived knowledge data must agree with the files it was derived from."""

import csv
import json
import re
from decimal import Decimal
from pathlib import Path

import docx
import pytest

from underwriting.tariff_engine.rule_loader import load_rules
from underwriting.tariff_engine.schedule import find_item, load_schedule, suggest_items


def _flat(text: str) -> str:
    text = text.lower().replace("\x96", "-").replace("–", "-").replace("—", "-")
    text = re.sub(r"[‘’`´]", "'", text)
    text = re.sub(r"[“”]", '"', text)
    text = re.sub(r"[\x00-\x1f]", " ", text)
    return re.sub(r"\s+", "", text)


def _pages(policy: str) -> list[str]:
    body = json.loads(Path(f"knowledge/tariff/{policy}/pages.json").read_text(encoding="utf-8"))
    return body["pages"]


def _row_cells(row) -> list[str]:
    found = []
    previous = None
    for cell in row.cells:
        if cell._tc is previous:
            continue
        previous = cell._tc
        found.append(" ".join(cell.text.split()))
    return found


@pytest.mark.parametrize("policy", ["CAR", "EAR"])
def test_every_schedule_item_is_the_row_printed_in_the_converted_tariff(policy):
    schedule = load_schedule(policy)
    document = docx.Document(f"knowledge/tariff/{policy}/{policy}.docx")
    table = document.tables[schedule.source["table_index"]]
    assert len(schedule.items) > 50
    for item in schedule.items:
        cells = _row_cells(table.rows[item.row])
        assert tuple(cells) == item.printed, item.item_id
        assert cells[2] == item.description
        if item.rates is not None:
            for position, value in enumerate(item.rates.values(), start=3):
                assert cells[position].rstrip("*").strip() == value, item.item_id
                assert Decimal(value) >= 0


def test_known_car_and_ear_rows():
    rcc, problem = find_item("CAR", "014043")
    assert problem is None
    assert rcc.description == "RCC Framed structure above 5 storeys and upto 10 storeys"
    assert rcc.rates == {"minimum_first_3_months": "2.00", "additional_per_month_beyond_3": "0.03"}
    assert rcc.excess == {"normal": "5000", "aog_major_perils_collapse": "20000", "currency": "INR"}
    assert rcc.page == 32
    compressors, problem = find_item("EAR", "010102")
    assert problem is None
    assert compressors.description == "Air Compressors"
    assert list(compressors.rates.values()) == ["2.25", "0.05", "0.025", "0.30"]
    assert compressors.excess == {"normal": "10000", "testing_period": "30000", "currency": "INR"}
    assert compressors.page == 44


def test_rows_without_a_printed_rate_are_not_given_one():
    schedule = load_schedule("EAR")
    referred = [item for item in schedule.items if item.status != "RATED"]
    assert referred
    assert all(item.rates is None and item.instruction for item in referred)
    above_500, problem = find_item("EAR", "073310D")
    assert problem is None
    assert above_500.status == "REFER"
    assert "TAC" in above_500.instruction


def test_a_risk_code_printed_on_two_rows_is_not_chosen_between():
    item, problem = find_item("EAR", "060803")
    assert item is None
    assert "more than one schedule row" in problem
    item, problem = find_item("CAR", "999999")
    assert item is None
    assert "not an item id or a risk code" in problem


def test_provisional_rates_and_missing_codes_carry_a_warning():
    other, _ = find_item("CAR", "211137")
    assert other.provisional is True
    assert any("provisional" in line for line in other.warnings)
    no_code, _ = find_item("CAR", "CAR-008")
    assert no_code.risk_code is None
    assert no_code.rates == {"minimum_first_3_months": "2.25", "additional_per_month_beyond_3": "0.035"}
    assert any("no clean risk code" in line for line in no_code.warnings)


def test_schedule_pages_are_where_the_row_is_printed():
    for policy in ("CAR", "EAR"):
        pages = [_flat(page) for page in _pages(policy)]
        for item in load_schedule(policy).items:
            if item.page is None or item.risk_code is None:
                continue
            assert item.risk_code.lower() in pages[item.page - 1], item.item_id


def test_rule_pages_hold_the_rule_excerpt():
    located = 0
    for rule in load_rules():
        source = rule.source_reference
        if source.page is None:
            continue
        pages = [_flat(page) for page in _pages(rule.policy_type)]
        here = pages[source.page - 1]
        following = pages[source.page] if source.page < len(pages) else ""
        assert _flat(source.excerpt) in here + following, rule.rule_id
        located += 1
    assert located >= 30


def test_converted_pagination_matches_the_tariff_index():
    car = _pages("CAR")
    assert "GENERAL REGULATIONS" in car[2]
    assert "RATE SCHEDULE FOR CONTRACTORS" in " ".join(car[31].split())
    ear = _pages("EAR")
    assert "GENERAL REGULATIONS" in ear[2]
    assert "Air Compressors" in ear[43]


def test_suggestions_are_ranked_rows_and_never_a_selection():
    found = suggest_items("EAR", "Erection of air compressors at a factory")
    assert found
    assert found[0].description == "Air Compressors"
    assert suggest_items("CAR", "") == ()


def test_zone_list_matches_the_workbook_and_marks_bad_rows():
    import openpyxl

    with open("underwriting/exposure_engine/data/eq_zones.csv", newline="", encoding="utf-8") as handle:
        rows = {row["pincode"]: row for row in csv.DictReader(handle)}
    with open("knowledge/eq_zone/bad_rows.csv", newline="", encoding="utf-8") as handle:
        bad = list(csv.DictReader(handle))
    assert rows["835205"]["zone"] == "IV"
    assert rows["835205"]["district"] == "RANCHI"
    assert rows["835205"]["status"] == "OK"
    assert {row["status"] for row in rows.values()} == {"OK", "CONFLICT"}
    assert bad
    assert all(row["reason"] for row in bad)
    sheet = openpyxl.load_workbook("master-files/EAR CAR Addons EQ Rate.xlsx", read_only=True, data_only=True)["Eq Zone "]
    seen: dict[str, set[str]] = {}
    for number, (pincode, _district, zone, _state) in enumerate(
        sheet.iter_rows(min_row=2, max_row=4000, max_col=4, values_only=True), start=2
    ):
        if any(int(row["sheet_row"]) == number for row in bad) or pincode is None:
            continue
        seen.setdefault(str(int(pincode)), set()).add(str(zone).split()[-1])
    for pincode, zones in seen.items():
        if rows[pincode]["status"] == "OK":
            assert rows[pincode]["zone"] in zones, pincode
    for row in bad:
        values = [cell for cell in next(sheet.iter_rows(min_row=int(row["sheet_row"]), max_row=int(row["sheet_row"]), max_col=4, values_only=True))]
        assert str(values[0]) == row["pincode"] or row["pincode"] == ""


def test_reference_positions_come_from_the_workbook_sheets():
    import openpyxl

    body = json.loads(Path("underwriting/addon_engine/data/reference_positions.json").read_text(encoding="utf-8"))
    book = openpyxl.load_workbook("master-files/EAR CAR Addons EQ Rate.xlsx", data_only=True)
    for policy, name in (("EAR", "EAR Addone "), ("CAR", "CAR Addone ")):
        covers = body[policy]
        assert len(covers) > 20
        sheet = book[name]
        for cover in covers:
            assert " ".join(str(sheet[cover["cell"]].value).split()) == cover["cover"]
            assert cover["position"] in {"AGREED_WITH_TERMS", "NOT_AGREED", "REFER", "NOT_STATED"}
    by_name = {cover["cover"]: cover for cover in body["EAR"]}
    assert by_name["Deliberate Damage"]["position"] == "NOT_AGREED"
    assert by_name["Waiver of FIR"]["position"] == "REFER"
    assert by_name["Design defect - DE4"]["remark"].startswith("Agreed for DE3")
