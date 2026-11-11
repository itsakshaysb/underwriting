"""Rebuild the derived knowledge data from the files in master-files/.

The master files are never changed. This script reads them and writes:

- knowledge/tariff/<CAR|EAR>/<name>.docx   the tariff converted from legacy .DOC
- knowledge/tariff/<CAR|EAR>/pages.json    the text of each page of the PDF conversion
- knowledge/eq_zone/bad_rows.csv           workbook pincode rows that were not used
- underwriting/tariff_engine/data/*.json   the basic rate schedules
- underwriting/exposure_engine/data/eq_zones.csv
- underwriting/addon_engine/data/reference_positions.json

It needs LibreOffice (soffice) for the .DOC conversion.

    python3 scripts/build_knowledge.py
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import docx
import openpyxl
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
MASTER = ROOT / "master-files"
WORKBOOK = MASTER / "EAR CAR Addons EQ Rate.xlsx"
KNOWLEDGE = ROOT / "knowledge"
TARIFF_DATA = ROOT / "underwriting" / "tariff_engine" / "data"
ZONE_DATA = ROOT / "underwriting" / "exposure_engine" / "data"
ADDON_DATA = ROOT / "underwriting" / "addon_engine" / "data"

PAGINATION = (
    "Page numbers are those of the LibreOffice PDF conversion of the legacy .DOC file. "
    "They may differ from the pagination of the original print."
)
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_CODE = re.compile(r"\d{5,7}[A-Z]?")
_LETTER = re.compile(r"^[‘'’]\s*[A-Z]\s*[’'‘]\s*-")
_INSTRUCTION = re.compile(r"refer|to be rated|TAC", re.IGNORECASE)
_ROMAN = {"1": "I", "2": "II", "3": "III", "4": "IV", "I": "I", "II": "II", "III": "III", "IV": "IV"}


def main() -> None:
    with tempfile.TemporaryDirectory() as raw:
        work = Path(raw)
        for policy in ("CAR", "EAR"):
            source = work / f"{policy}.DOC"
            shutil.copyfile(MASTER / f"{policy}.DOC", source)
            for kind in ("docx", "pdf"):
                subprocess.run(
                    ["soffice", "--headless", "--convert-to", kind, "--outdir", str(work), str(source)],
                    check=True,
                    capture_output=True,
                )
            target = KNOWLEDGE / "tariff" / policy
            target.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(work / f"{policy}.docx", target / f"{policy}.docx")
            pages = [page.extract_text() or "" for page in PdfReader(str(work / f"{policy}.pdf")).pages]
            _write_json(target / "pages.json", {"pagination": PAGINATION, "pages": pages})
    build_schedules()
    build_additional_covers()
    build_rule_pages()
    build_zones()
    build_reference_positions()


def build_schedules() -> None:
    TARIFF_DATA.mkdir(parents=True, exist_ok=True)
    for policy in ("CAR", "EAR"):
        folder = KNOWLEDGE / "tariff" / policy
        document = docx.Document(str(folder / f"{policy}.docx"))
        pages = json.loads((folder / "pages.json").read_text(encoding="utf-8"))["pages"]
        index, table = _schedule_table(document)
        rows = [_cells(row) for row in table.rows]
        items = car_items(rows) if policy == "CAR" else ear_items(rows)
        span = _schedule_pages(policy, pages)
        for item in items:
            item["page"] = _page_of(item, pages, span)
        _fill_pages_between(items)
        body = {
            "policy_type": policy,
            "source": {
                "document": f"master-files/{policy}.DOC",
                "converted": f"knowledge/tariff/{policy}/{policy}.docx",
                "table_index": index,
                "section": _schedule_title(policy),
                "pagination": PAGINATION,
            },
            "columns": rows[1],
            "items": items,
        }
        _write_json(TARIFF_DATA / f"{policy.lower()}_basic_rates.json", body)


def _schedule_title(policy: str) -> str:
    if policy == "CAR":
        return "PART 1- RATE SCHEDULE FOR CONTRACTORS' ALL RISKS INSURANCE HAVING SUM INSURED UPTO RS.100 CRORES"
    return "RATE SCHEDULE FOR ERECTION ALL RISKS/ STORAGE CUM ERECTION INSURANCE"


def _schedule_table(document):
    for index, table in enumerate(document.tables):
        head = _cells(table.rows[0])
        if head and head[0] == "Risk Code" and len(table.rows) > 50:
            return index, table
    raise SystemExit("rate schedule table was not found")


def _cells(row) -> list[str]:
    found: list[str] = []
    previous = None
    for cell in row.cells:
        if cell._tc is previous:
            continue
        previous = cell._tc
        found.append(" ".join(cell.text.split()))
    return found


def _is_header(cells: list[str]) -> bool:
    if not any(cells):
        return True
    if cells[0] == "Risk Code":
        return True
    joined = "".join(cells).replace("(", "").replace(")", "")
    return joined in ("1234567", "12345678", "123456789")


def _rate(text: str) -> tuple[str | None, bool]:
    cleaned = text.strip()
    provisional = cleaned.endswith("*")
    cleaned = cleaned.rstrip("*").strip()
    if _NUMBER.fullmatch(cleaned) is None:
        return None, provisional
    return cleaned, provisional


def _excess(text: str) -> str | None:
    cleaned = text.strip().strip("*").replace("/-", "").strip().rstrip(".")
    if re.fullmatch(r"\d{1,3}(?:,\d{2,3})*|\d+", cleaned) is None:
        return None
    return cleaned.replace(",", "")


def _code(text: str) -> tuple[str | None, bool]:
    cleaned = text.strip()
    if _CODE.fullmatch(cleaned):
        return cleaned, True
    return (cleaned or None), False


def _item(policy: str, row: int, cells: list[str], group: str | None) -> dict:
    code, clean_code = _code(cells[0])
    return {
        "item_id": f"{policy}-{row:03d}",
        "row": row,
        "risk_code": code if clean_code else None,
        "risk_code_as_printed": cells[0],
        "serial": cells[1],
        "group": group,
        "description": cells[2],
        "printed": cells,
        "status": "REFER",
        "rates": None,
        "excess": None,
        "provisional": False,
        "instruction": None,
        "notes": [],
        "warnings": [] if clean_code else ["the tariff prints no clean risk code for this row"],
    }


def car_items(rows: list[list[str]]) -> list[dict]:
    items: list[dict] = []
    group: str | None = None
    for row, cells in enumerate(rows):
        if _is_header(cells):
            continue
        if len(cells) == 1:
            text = cells[0]
            if _is_note(text):
                if items:
                    items[-1]["notes"].append(text)
                continue
            group = _heading(text)
            continue
        if len(cells) == 3 and not _CODE.fullmatch(cells[0]):
            group = _heading(cells[2])
            continue
        standalone = re.fullmatch(r"\d+(\s*[A-Z])?", cells[1]) is not None
        item = _item("CAR", row, cells, None if standalone else group)
        if standalone:
            group = None
        if len(cells) == 7:
            minimum, first = _rate(cells[3])
            monthly, second = _rate(cells[4])
            if minimum is not None and monthly is not None:
                item["status"] = "RATED"
                item["rates"] = {"minimum_first_3_months": minimum, "additional_per_month_beyond_3": monthly}
                item["provisional"] = first or second
            item["excess"] = _excess_pair(item, cells[5], cells[6], ("normal", "aog_major_perils_collapse"))
        else:
            item["instruction"] = " | ".join(cell for cell in cells[2:] if cell)
        if item["provisional"]:
            item["warnings"].append("the tariff marks this rate as provisional, with reference to TAC for the final rate")
        items.append(item)
    return items


def ear_items(rows: list[list[str]]) -> list[dict]:
    items: list[dict] = []
    parent: str | None = None
    for row, cells in enumerate(rows):
        if _is_header(cells):
            continue
        if any(_LETTER.match(cell) for cell in cells):
            parent = None
            continue
        if len(cells) < 3 or not cells[2]:
            text = " ".join(cell for cell in cells if cell)
            if text and items:
                items[-1]["notes"].append(text)
            continue
        if not cells[0] and not cells[1]:
            if items:
                items[-1]["notes"].append(cells[2])
            continue
        rated = len(cells) >= 8 and all(_rate(cell)[0] is not None for cell in cells[3:7])
        rest = [cell for cell in cells[3:] if cell]
        sub_item = re.fullmatch(r"-*", cells[1]) is not None
        if not rated and not _INSTRUCTION.search(" ".join(cells[2:])):
            parent = _heading(cells[2])
            if rest:
                items.append(_ear_parent_note(row, cells, rest))
            continue
        if not sub_item:
            parent = None
        item = _item("EAR", row, cells, parent if sub_item else None)
        if rated:
            item["status"] = "RATED"
            item["rates"] = {
                "first_month_plus_one_month_testing": cells[3],
                "per_month_subsequent_10_months": cells[4],
                "per_month_beyond_12_months": cells[5],
                "per_month_testing_extension_within_policy_period": cells[6],
            }
            if len(cells) == 9:
                item["excess"] = _excess_pair(item, cells[7], cells[8], ("normal", "testing_period"))
            else:
                item["excess"] = {"as_printed": cells[7]}
                item["warnings"].append("the excess is not printed as two amounts and is shown as printed")
        else:
            item["instruction"] = " | ".join(rest) if rest else cells[2]
        items.append(item)
    return items


def _ear_parent_note(row: int, cells: list[str], rest: list[str]) -> dict:
    item = _item("EAR", row, cells, None)
    item["instruction"] = " | ".join(rest)
    return item


def _excess_pair(item: dict, first: str, second: str, names: tuple[str, str]) -> dict:
    one = _excess(first)
    two = _excess(second)
    if "*" in first + second:
        item["warnings"].append("the excess carries a footnote in the tariff; see the notes")
    if one is None or two is None:
        item["warnings"].append("the excess is not printed as two clean amounts and is shown as printed")
        return {"as_printed": f"{first} | {second}"}
    return {names[0]: one, names[1]: two, "currency": "INR"}


def _is_note(text: str) -> bool:
    lowered = text.lower()
    if lowered.startswith(("note", "*", "delhi metro")):
        return True
    return "deleted vide" in lowered


def _heading(text: str) -> str:
    cut = re.split(r"\s+Engg/", text, maxsplit=1)[0]
    return cut.strip().rstrip("–-: ").strip()


def _schedule_pages(policy: str, pages: list[str]) -> range:
    flat = [re.sub(r"\s+", " ", text) for text in pages]
    first_item = "Other than RCC and not more than 2 storeys" if policy == "CAR" else "Air Compressors"
    first = next(number for number, text in enumerate(flat, start=1) if first_item in text)
    last = next(
        number
        for number, text in enumerate(pages, start=1)
        if number > first and re.search(r"^\s*ENDORSEMENTS\b", text, re.MULTILINE)
    )
    return range(first, last + 1)


def _page_of(item: dict, pages: list[str], span: range) -> int | None:
    words = re.findall(r"[A-Za-z]{3,}", item["description"])[:5]
    by_code: list[int] = []
    by_words: list[int] = []
    for number in span:
        flat = re.sub(r"\s+", " ", pages[number - 1])
        if item["risk_code"] and item["risk_code"] in flat:
            by_code.append(number)
        if words and all(word in flat for word in words):
            by_words.append(number)
    both = [number for number in by_code if number in by_words]
    for found in (both, by_code, by_words):
        if len(found) == 1:
            return found[0]
    return None


def _fill_pages_between(items: list[dict]) -> None:
    """Rows are in document order, so a row between two rows on the same page is on that page."""
    known = [(index, item["page"]) for index, item in enumerate(items) if item["page"] is not None]
    for (left, left_page), (right, right_page) in zip(known, known[1:]):
        if left_page != right_page:
            continue
        for index in range(left + 1, right):
            items[index]["page"] = left_page


def build_additional_covers() -> None:
    """The annex table of additional covers and their rating group codes, as printed, for projects above Rs 100 crore."""
    body: dict[str, object] = {}
    for policy in ("CAR", "EAR"):
        folder = KNOWLEDGE / "tariff" / policy
        document = docx.Document(str(folder / f"{policy}.docx"))
        pages = json.loads((folder / "pages.json").read_text(encoding="utf-8"))["pages"]
        extras: dict[str, str] = {}
        rows: list[dict] = []
        index = None
        for number, table in enumerate(document.tables):
            head = _cells(table.rows[0])
            if head[:2] == ["GROUP CODE", "EXTRA RATES"]:
                for row in table.rows[1:]:
                    code, rate = _cells(row)
                    letter = re.sub(r"[^A-Z0-9]", "", code.upper()).replace("0", "O")
                    found = _NUMBER.search(rate)
                    extras[letter] = found.group(0) if found else "0"
            if len(head) == 5 and head[1] == "Additional Covers" and head[3].lower() == "rating group code":
                index = number
                for position, row in enumerate(table.rows):
                    cells = _cells(row)
                    if len(cells) != 5 or not re.fullmatch(r"[a-z]\)", cells[0]):
                        continue
                    codes = [code.upper().replace("0", "O") for code in cells[3].split()]
                    rows.append(
                        {
                            "row": position,
                            "letter": cells[0],
                            "cover": cells[1],
                            "limits": cells[2],
                            "group_codes": codes,
                            "rates_as_printed": cells[4],
                            "printed": cells,
                        }
                    )
        if index is None or not extras:
            raise SystemExit(f"{policy}: the additional covers table was not found")
        body[policy] = {
            "source": {
                "document": f"master-files/{policy}.DOC",
                "converted": f"knowledge/tariff/{policy}/{policy}.docx",
                "table_index": index,
                "section": "ANNEXURE I, Rates for additional covers",
                "page": page_of_excerpt("Free automatic reinstatement clause", pages),
                "pagination": PAGINATION,
            },
            "extra_rate_per_mille_by_group": extras,
            "rows": rows,
        }
    ADDON_DATA.mkdir(parents=True, exist_ok=True)
    _write_json(ADDON_DATA / "additional_covers.json", body)


def flatten(text: str) -> str:
    """Lower-case text with dashes, quotes, and spacing made uniform, for locating an excerpt on a page."""
    text = text.lower().replace("\x96", "-").replace("–", "-").replace("—", "-")
    text = re.sub(r"[‘’`´]", "'", text)
    text = re.sub(r"[“”]", '"', text)
    text = re.sub(r"[\x00-\x1f]", " ", text)
    return re.sub(r"\s+", "", text)


def page_of_excerpt(excerpt: str, pages: list[str]) -> int | None:
    """The first page that holds the excerpt, or the first page of two it runs across."""
    needle = flatten(excerpt)
    if not needle:
        return None
    flat = [flatten(page) for page in pages]
    for number, text in enumerate(flat, start=1):
        if needle in text:
            return number
    for number in range(1, len(flat)):
        joined = flat[number - 1] + flat[number]
        if needle in joined:
            return number
    return None


def build_rule_pages() -> None:
    rules_dir = ROOT / "underwriting" / "tariff_engine" / "rules"
    for policy in ("CAR", "EAR"):
        path = rules_dir / f"{policy.lower()}.json"
        rules = json.loads(path.read_text(encoding="utf-8"))
        located = 0
        for rule in rules:
            source = rule["source_reference"]
            name = source["document"].rsplit("/", 1)[-1]
            if not name.upper().endswith(".DOC"):
                continue
            owner = name.rsplit(".", 1)[0].upper()
            pages = json.loads((KNOWLEDGE / "tariff" / owner / "pages.json").read_text(encoding="utf-8"))["pages"]
            page = page_of_excerpt(source["excerpt"], pages)
            source["page"] = page
            if page is None:
                source.pop("page_source", None)
                continue
            located += 1
            source["page_source"] = f"knowledge/tariff/{owner}/pages.json"
            source["pagination"] = PAGINATION
        path.write_text(json.dumps(rules, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{policy} rules: {located} of {len(rules)} excerpts located on a page")


def build_zones() -> None:
    sheet = openpyxl.load_workbook(str(WORKBOOK), read_only=True, data_only=True)["Eq Zone "]
    good: dict[str, set[tuple[str, str, str]]] = {}
    bad: list[tuple[int, str, str, str, str, str]] = []
    for number, row in enumerate(sheet.iter_rows(min_row=2, max_col=4, values_only=True), start=2):
        pincode, district, zone, state = row
        if pincode is None and district is None and zone is None and state is None:
            continue
        reason = _zone_row_problem(pincode, district, zone, state)
        if reason:
            bad.append((number, _show(pincode), _show(district), _show(zone), _show(state), reason))
            continue
        code = _ROMAN[str(zone).strip().split()[-1].upper()]
        good.setdefault(str(int(pincode)), set()).add((code, str(district).strip(), str(state).strip()))
    conflicts = {pin for pin, found in good.items() if len({item[0] for item in found}) > 1}
    ZONE_DATA.mkdir(parents=True, exist_ok=True)
    with (ZONE_DATA / "eq_zones.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["pincode", "zone", "district", "state", "status"])
        for pin in sorted(good):
            found = sorted(good[pin])
            if pin in conflicts:
                zones = "/".join(sorted({item[0] for item in found}))
                writer.writerow([pin, zones, found[0][1], found[0][2], "CONFLICT"])
            else:
                writer.writerow([pin, found[0][0], found[0][1], found[0][2], "OK"])
    report = KNOWLEDGE / "eq_zone"
    report.mkdir(parents=True, exist_ok=True)
    with (report / "bad_rows.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["sheet_row", "pincode", "district", "eq_zone", "state", "reason"])
        writer.writerows(bad)
    print(f"eq zones: {len(good)} pincodes, {len(conflicts)} with conflicting zones, {len(bad)} bad rows")


def _zone_row_problem(pincode, district, zone, state) -> str | None:
    if not isinstance(pincode, (int, float)) or not 100000 <= int(pincode) <= 999999:
        return "pincode is not a six digit number"
    if not isinstance(zone, str) or str(zone).strip().split()[-1].upper() not in _ROMAN:
        return "EQ zone is not Zone I, II, III, or IV"
    if not isinstance(district, str) or not district.strip():
        return "district is not text"
    if not isinstance(state, str) or not re.search(r"[A-Za-z]", state):
        return "state is not text"
    return None


def _show(value) -> str:
    return "" if value is None else str(value)


def build_reference_positions() -> None:
    book = openpyxl.load_workbook(str(WORKBOOK), data_only=True)
    body: dict[str, object] = {
        "source": {
            "document": "master-files/EAR CAR Addons EQ Rate.xlsx",
            "note": (
                "Reference only. These are the add-on positions generally given. "
                "Agreed and not agreed positions change from case to case."
            ),
        }
    }
    for policy, name in (("EAR", "EAR Addone "), ("CAR", "CAR Addone ")):
        sheet = book[name]
        merged = {}
        for block in sheet.merged_cells.ranges:
            top = sheet.cell(block.min_row, block.min_col).value
            for row in range(block.min_row, block.max_row + 1):
                for column in range(block.min_col, block.max_col + 1):
                    merged[(row, column)] = top
        covers = []
        for row in range(1, sheet.max_row + 1):
            cover = sheet.cell(row, 1).value
            remark = sheet.cell(row, 2).value
            if remark is None:
                remark = merged.get((row, 2))
            if not isinstance(cover, str) or not cover.strip():
                continue
            if cover.strip().lower() in ("addons", "project cost", "service"):
                continue
            text = " ".join(str(remark).split()) if remark is not None else ""
            covers.append(
                {
                    "cover": " ".join(cover.split()),
                    "remark": text,
                    "position": _position(text),
                    "sheet": name.strip(),
                    "cell": f"A{row}",
                }
            )
        body[policy] = covers
    ADDON_DATA.mkdir(parents=True, exist_ok=True)
    _write_json(ADDON_DATA / "reference_positions.json", body)


def _position(remark: str) -> str:
    lowered = remark.lower()
    if not lowered:
        return "NOT_STATED"
    if lowered.startswith("not agreed"):
        return "NOT_AGREED"
    if any(marker in lowered for marker in ("to be checked", "to be agreed", "please confirm", "mutual consent")):
        return "REFER"
    return "AGREED_WITH_TERMS"


def _write_json(path: Path, body: object) -> None:
    path.write_text(json.dumps(body, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
