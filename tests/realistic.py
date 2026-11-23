"""Fictional submissions laid out the way real ones arrive.

The proposal forms use the question rows of the forms printed in the CAR and EAR tariffs, read from the converted
tariffs under knowledge/, and are filled in as a proposer would. Every name, address, and value is invented.

Each submission lists the facts a careful reader would take from it, so the extraction can be measured.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import docx

from samples import build_pdf, document_bytes, workbook_bytes
from underwriting.document_intelligence.values import CoverFlag, Duration, Identifier, Money


_REPO = Path(__file__).resolve().parent.parent


def inr(amount: str) -> Money:
    return Money(Decimal(amount), "INR")


def cover(amount: str) -> CoverFlag:
    return CoverFlag(True, inr(amount))


@dataclass(frozen=True)
class Submission:
    name: str
    policy_type: str
    documents: tuple[tuple[str, str, bytes], ...]
    expected: dict[str, object]
    expected_conflicts: tuple[str, ...] = ()
    expected_flags: tuple[str, ...] = ()
    known_unread: tuple[str, ...] = ()
    must_stay_empty: tuple[str, ...] = ()
    notes: dict[str, str] = field(default_factory=dict)


@lru_cache(maxsize=None)
def tariff_form_rows(policy_type: str) -> tuple[tuple[str, ...], ...]:
    """The rows of the proposal form printed in the tariff, with merged cells counted once."""
    document = docx.Document(str(_REPO / "knowledge" / "tariff" / policy_type / f"{policy_type}.docx"))
    for table in document.tables:
        head = [" ".join(cell.text.split()) for cell in table.rows[0].cells]
        if head[:2] == ["S. No.", "Details"] and len(table.rows) > 60:
            rows = []
            for row in table.rows:
                cells = []
                previous = None
                for cell in row.cells:
                    if cell._tc is previous:
                        continue
                    previous = cell._tc
                    cells.append(" ".join(cell.text.split()))
                rows.append(tuple(cells))
            return tuple(rows)
    raise AssertionError(f"proposal form not found in the {policy_type} tariff")


def filled_form(policy_type: str, answers: dict[int, object]) -> list[list[str]]:
    """The tariff form with answers written in. An answer is the list of answer cells for a row, or a
    (question text, answer cells) pair where the proposer writes inside the question, as the EAR form asks."""
    rows = []
    for index, cells in enumerate(tariff_form_rows(policy_type)):
        serial, question = cells[0], cells[1] if len(cells) > 1 else ""
        answer = answers.get(index)
        if answer is None:
            rows.append(list(cells))
        elif isinstance(answer, tuple):
            rows.append([serial, answer[0], *answer[1]])
        else:
            rows.append([serial, question, *answer])
    return rows


def form_docx(title: str, rows: list[list[str]]) -> bytes:
    def fill(document) -> None:
        document.add_heading(title, level=1)
        width = max(len(row) for row in rows)
        table = document.add_table(rows=len(rows), cols=width)
        for row_index, row in enumerate(rows):
            for column, text in enumerate(row):
                table.cell(row_index, column).text = text

    return document_bytes(fill)


def form_xlsx(title: str, rows: list[list[str]]) -> bytes:
    def fill(workbook) -> None:
        sheet = workbook.active
        sheet.title = "Proposal"
        sheet.append([title])
        for row in rows:
            sheet.append(row)

    return workbook_bytes(fill)


def boq_xlsx(lines: list[tuple[str, str, str, int, int]]) -> bytes:
    def fill(workbook) -> None:
        sheet = workbook.active
        sheet.title = "BOQ"
        sheet.append(["Bill of Quantities"])
        sheet.append(["Item", "Description", "Unit", "Quantity", "Rate (Rs.)", "Amount (Rs.)"])
        total = 0
        for item, description, unit, quantity, rate in lines:
            sheet.append([item, description, unit, quantity, rate, quantity * rate])
            total += quantity * rate
        sheet.append(["", "Total", "", "", "", total])

    return workbook_bytes(fill)


def _car_tower() -> Submission:
    answers = {
        1: ["Northvale Housing Development Authority, 12 Civic Centre Road, Ranchi 834001. Housing board."],
        2: ["Rivergate Infrastructure Pvt Ltd, 14 Canal Road, Pune 411001. Civil contractors."],
        3: ["Hillstone Piling Works, Ranchi. Piling."],
        5: ["Principal and Contractor jointly"],
        7: ["Construction of a residential tower, basement plus ground plus 9 storeys, with external development works"],
        9: ["RCC framed structure, 10 storeys above basement"],
        11: ["Yes, basement excavation to 4.5 m"],
        12: ["Yes, bored cast in situ piles"],
        17: ["", "", "", "No"],
        19: ["", "Yes", "", ""],
        22: ["", "Yes", "", ""],
        25: ["a)", "Plot 7, Sector 4, Harmu Housing Colony, Ranchi 835205"],
        26: ["b)", "Ranchi Junction, 6 km"],
        29: ["Yes"],
        31: ["No"],
        43: ["24 months from 01/04/2027", "to 31/03/2029"],
        44: ["12 months, from 01/04/2029", "To 31/03/2030"],
        45: ["c)", "31/03/2029"],
        46: ["24 months, from 01/04/2027", "To 31/03/2029"],
        56: ["Rs. 45,00,00,000", ""],
        57: ["Rs. 3,00,00,000", ""],
        58: ["Nil", ""],
        60: ["Rs. 48,00,00,000", ""],
        61: ["Rs. 20,00,000", ""],
        62: ["Rs. 50,00,000", ""],
        63: ["Rs. 1,00,00,000", ""],
        67: ["Rs. 50,00,000", ""],
        68: ["Rs. 1,00,00,000", ""],
        69: ["", "No"],
    }
    letter = "\n".join(
        [
            "Rivergate Infrastructure Pvt Ltd",
            "14 Canal Road, Pune 411001",
            "",
            "Request for quotation: Contractor's All Risks insurance",
            "",
            "Dear Sir,",
            "We have been awarded the construction of a residential tower for the Northvale Housing",
            "Development Authority at Harmu Housing Colony, Ranchi. The contract price is Rs. 45 Crores and",
            "the works are expected to take 24 months, followed by a defects liability period of 12 months.",
            "Please quote for Contractor's All Risks cover including third party liability, removal of",
            "debris and the owner's surrounding property. The proposal form and the bill of quantities",
            "are enclosed.",
            "Yours faithfully,",
            "Authorised signatory",
        ]
    )
    boq = boq_xlsx(
        [
            ("1", "Earthwork in excavation for basement", "cum", 18000, 450),
            ("2", "Bored cast in situ piles 600 mm dia", "m", 9600, 5200),
            ("3", "RCC M30 in columns, beams and slabs", "cum", 21000, 9800),
            ("4", "Reinforcement steel Fe500D", "MT", 3100, 68000),
            ("5", "Brick masonry and plaster", "sqm", 64000, 1150),
        ]
    )
    return Submission(
        name="CAR residential tower: tariff proposal form (Word), request letter (PDF), bill of quantities (Excel)",
        policy_type="CAR",
        documents=(
            ("proposal_form.docx", "PROPOSAL", form_docx("Proposal for Contractor's All Risks Insurance", filled_form("CAR", answers))),
            ("request_letter.pdf", "RFQ", build_pdf([letter])),
            ("bill_of_quantities.xlsx", "BOQ", boq),
        ),
        expected={
            "principal": "Northvale Housing Development Authority",
            "contractor": "Rivergate Infrastructure Pvt Ltd",
            "subcontractors": "Hillstone Piling Works",
            "insured": "Principal and Contractor jointly",
            "project_description": "residential tower",
            "project_location": "Harmu Housing Colony",
            "pincode": Identifier("835205"),
            "contract_value": inr("450000000"),
            "sum_insured": inr("480000000"),
            "project_duration": Duration(24, "month"),
            "maintenance_period": Duration(12, "month"),
            "debris_removal_limit": inr("5000000"),
            "surrounding_property_limit": inr("10000000"),
            "third_party_liability": inr("5000000"),
            "cpm": cover("2000000"),
        },
        must_stay_empty=("customs_duty", "air_freight", "testing_period", "erected_value"),
        notes={"sum_insured": "TOTAL VALUE OF CONSTRUCTION under the form's SUM INSURED heading"},
    )


def _ear_compressors() -> Submission:
    answers = {
        1: ["Eastbrook Gases Ltd, Industrial Area Phase II, Ranchi 835205. Industrial gases."],
        2: ["Apex Erectors and Engineers, 22 Strand Lane, Kolkata 700001. Mechanical erection."],
        5: ["Principal and Contractor"],
        7: ["Air compressor station"],
        8: ["Erection of 4 nos. centrifugal air compressors of 2,500 cfm each, with dryers, receivers and piping"],
        9: ["", "", "", "No"],
        15: ["Brand new", "", "", ""],
        17: ["", "Yes", "", ""],
        23: ["Eastbrook Gases Ltd, Industrial Area Phase II, Ranchi 835205", "", "", ""],
        24: ["Ranchi Junction, 9 km", "", "", ""],
        26: ["", "", "", "No"],
        31: ["", "", "", "No"],
        42: ["", "2", "months", ""],
        43: ("g) Period of Insurance required including test run 14 months", ["from", "01/06/2027", "to", "31/07/2028"]),
        45: ["", "Rs. 6,00,00,000", "", ""],
        46: ["", "Rs. 4,80,00,000", "", ""],
        47: ["", "Rs. 40,00,000", "", ""],
        48: ["", "Rs. 80,00,000", "", ""],
        50: ["", "Rs. 9,00,00,000", "", ""],
        51: ["", "Rs. 15,00,000", "", ""],
        52: ["", "Rs. 60,00,000", "", ""],
        53: ["", "Rs. 1,25,00,000", "", ""],
        55: ["Rs. 1,00,00,000", "", "", ""],
        56: ["Nil", "", "", ""],
        57: ["", "Rs. 18,00,00,000", "", ""],
        58: ["", "Rs. 25,00,000", "", ""],
        59: ["", "Rs. 15,00,000", "", ""],
        60: ["", "Rs. 2,00,00,000", "", ""],
        69: ["", "Rs. 30,00,000", "", ""],
        70: ["", "Rs. 10,00,000", "", ""],
        72: ["", "Rs. 50,00,000", "", ""],
        73: ["", "Rs. 1,00,00,000", "", ""],
        74: ["", "Rs. 21,80,00,000", "", ""],
        76: ["", "", "", "No"],
    }

    def equipment(workbook) -> None:
        sheet = workbook.active
        sheet.title = "Equipment"
        sheet.append(["Equipment list"])
        sheet.append(["Tag", "Description", "Make", "Origin", "Value (Rs.)"])
        sheet.append(["K-101", "Centrifugal air compressor 2,500 cfm", "Norvik", "Imported", 15000000])
        sheet.append(["K-102", "Centrifugal air compressor 2,500 cfm", "Norvik", "Imported", 15000000])
        sheet.append(["K-103", "Centrifugal air compressor 2,500 cfm", "Bharat Turbo", "Indigenous", 13500000])
        sheet.append(["K-104", "Centrifugal air compressor 2,500 cfm", "Bharat Turbo", "Indigenous", 13500000])

    return Submission(
        name="EAR air compressor station: tariff proposal form (Word), equipment list (Excel)",
        policy_type="EAR",
        documents=(
            ("proposal_form.docx", "PROPOSAL", form_docx("Proposal for Erection All Risks Insurance", filled_form("EAR", answers))),
            ("equipment_list.xlsx", "EQUIPMENT_LIST", workbook_bytes(equipment)),
        ),
        expected={
            "principal": "Eastbrook Gases Ltd",
            "contractor": "Apex Erectors and Engineers",
            "insured": "Principal and Contractor",
            "project_type": "Air compressor station",
            "project_description": "centrifugal air compressors",
            "project_location": "Industrial Area Phase II",
            "pincode": Identifier("835205"),
            "project_duration": Duration(14, "month"),
            "testing_period": Duration(2, "month"),
            "erected_value": inr("180000000"),
            "sum_insured": inr("180000000"),
            "debris_removal_limit": inr("2500000"),
            "surrounding_property_limit": inr("20000000"),
            "third_party_liability": inr("5000000"),
            "cpm": cover("1500000"),
            "customs_duty": cover("3000000"),
            "air_freight": cover("1000000"),
        },
        must_stay_empty=("contract_value", "maintenance_period"),
        notes={
            "sum_insured": "the Completely Erected value, which is the sum of the items in General Regulation 5",
            "customs_duty": "item 12.7 Additional Customs Duty, not the customs duty inside the landed cost",
        },
    )


def _car_road() -> Submission:
    form = [list(row) for row in tariff_form_rows("CAR")]
    answers = {
        1: "Tirhut Road Development Corporation, Circuit House Road, Muzaffarpur 842001",
        2: "Sagarmatha Constructions Ltd, 5 Station Road, Patna 800001",
        5: "Contractor",
        7: "Construction of a 14 km four lane road in plain area, with 22 culverts and two minor bridges",
        25: "Bypass alignment km 0 to km 14, Muzaffarpur, Bihar 842001",
        31: "Yes",
        44: "24 months",
        46: "18 months",
        56: "Rs. 62.5 Crores",
        60: "Rs. 62.5 Crores",
        62: "Rs. 75 Lakhs",
        67: "Rs. 1 Crore",
    }
    rows = [["Details", "Answer"]]
    for index, cells in enumerate(form):
        if index in answers:
            rows.append([cells[1], answers[index]])
    return Submission(
        name="CAR road project: tariff questions typed into Excel, amounts in crores and lakhs",
        policy_type="CAR",
        documents=(("proposal.xlsx", "PROPOSAL", form_xlsx("CAR proposal", rows)),),
        expected={
            "principal": "Tirhut Road Development Corporation",
            "contractor": "Sagarmatha Constructions Ltd",
            "insured": "Contractor",
            "project_description": "four lane road",
            "project_location": "Bypass alignment",
            "pincode": Identifier("842001"),
            "contract_value": inr("625000000"),
            "sum_insured": inr("625000000"),
            "project_duration": Duration(18, "month"),
            "maintenance_period": Duration(24, "month"),
            "debris_removal_limit": inr("7500000"),
            "third_party_liability": inr("10000000"),
        },
        must_stay_empty=("cpm", "customs_duty", "air_freight", "surrounding_property_limit"),
    )


def _ear_transformers() -> Submission:
    answers = {
        1: ["Meridian Power Transmission Ltd, Grid Bhawan, Jamshedpur 831001. Power utility."],
        2: ["Voltline Projects Pvt Ltd, 9 Park Street, Kolkata 700001. Electrical contractors."],
        5: ["Principal, Contractor and Sub-contractors"],
        7: ["220 kV substation"],
        8: ["Erection of 2 nos. 160 MVA power transformers with 220 kV switchyard equipment"],
        15: ["Brand new", "", "", ""],
        23: ["Meridian 220 kV substation, Adityapur, Jamshedpur 831001", "", "", ""],
        42: ["", "1", "months", ""],
        43: ("g) Period of Insurance required including test run 10 months", ["from", "01/07/2027", "to", "30/04/2028"]),
        57: ["", "Rs. 31,00,00,000/-", "", ""],
        58: ["", "Rs. 30,00,000/-", "", ""],
        72: ["", "Rs. 1,00,00,000/-", "", ""],
        74: ["", "Rs. 32,30,00,000/-", "", ""],
    }

    def details(workbook) -> None:
        sheet = workbook.active
        sheet.title = "Risk details"
        sheet.append(["Sum insured", "INR 32,00,00,000"])
        sheet.append(["Earthquake zone", "Zone III"])
        sheet.append(["Nature of occupancy", "Industrial"])

    return Submission(
        name="EAR transformers: tariff proposal form (Word) and a broker sheet that states a different sum insured",
        policy_type="EAR",
        documents=(
            ("proposal_form.docx", "PROPOSAL", form_docx("Proposal for Erection All Risks Insurance", filled_form("EAR", answers))),
            ("broker_risk_details.xlsx", "OTHER", workbook_bytes(details)),
        ),
        expected={
            "principal": "Meridian Power Transmission Ltd",
            "contractor": "Voltline Projects Pvt Ltd",
            "project_type": "220 kV substation",
            "project_description": "160 MVA power transformers",
            "project_location": "Adityapur",
            "pincode": Identifier("831001"),
            "project_duration": Duration(10, "month"),
            "testing_period": Duration(1, "month"),
            "erected_value": inr("310000000"),
            "debris_removal_limit": inr("3000000"),
            "third_party_liability": inr("10000000"),
        },
        expected_conflicts=("sum_insured",),
        must_stay_empty=("customs_duty", "air_freight", "contract_value"),
        notes={"sum_insured": "the form gives Rs 31 crore and the broker sheet gives Rs 32 crore"},
    )


def _car_untidy() -> Submission:
    """A form filled in the loose way people do. A vague answer must be flagged for a person, never turned into a figure."""
    answers = {
        1: ["Lakeside Township Developers, Ranchi"],
        2: ["Brightstone Builders, near NH-33, Ranchi"],
        7: ["G+4 RCC apartment block with compound wall"],
        25: ["a)", "Survey no. 118, off NH-33, Namkum, Ranchi"],
        44: ["Not required", ""],
        46: ["2 years approx.", ""],
        56: ["Rs. 9.4 Cr approx.", ""],
        60: ["As per BOQ enclosed", ""],
        62: ["5% of contract value", ""],
        67: ["Rs 25 lakhs AOA / Rs 50 lakhs AOY", ""],
    }
    return Submission(
        name="CAR apartment block: tariff proposal form filled in loosely, with vague answers and blanks",
        policy_type="CAR",
        documents=(
            ("proposal_form.docx", "PROPOSAL", form_docx("Proposal for Contractor's All Risks Insurance", filled_form("CAR", answers))),
        ),
        expected={
            "principal": "Lakeside Township Developers",
            "contractor": "Brightstone Builders",
            "project_description": "apartment block",
            "project_location": "Namkum",
        },
        expected_flags=("project_duration", "contract_value", "sum_insured", "debris_removal_limit", "third_party_liability"),
        must_stay_empty=(
            "pincode",
            "cpm",
            "surrounding_property_limit",
            "insured",
            "subcontractors",
            "flood_exposure",
            "maintenance_period",
        ),
        notes={
            "project_duration": "'2 years approx.' is not a firm period",
            "contract_value": "'Rs. 9.4 Cr approx.' is not a firm amount",
            "maintenance_period": "'Not required' means no maintenance cover is asked for",
        },
    )


def _blank_forms() -> Submission:
    return Submission(
        name="Blank CAR and EAR tariff proposal forms, nothing filled in",
        policy_type="CAR",
        documents=(
            ("blank_car_form.docx", "PROPOSAL", form_docx("Proposal for Contractor's All Risks Insurance", filled_form("CAR", {}))),
            ("blank_ear_form.docx", "PROPOSAL", form_docx("Proposal for Erection All Risks Insurance", filled_form("EAR", {}))),
        ),
        expected={},
        must_stay_empty=tuple(
            sorted({name for _question, fields, _printed in __import__("underwriting.document_intelligence.proposal_form", fromlist=["QUESTIONS"]).QUESTIONS for name in fields})
        ),
    )


def _letter_only() -> Submission:
    """Facts written in running prose. The reader does not take values out of sentences, and this records that."""
    letter = "\n".join(
        [
            "Request for quotation: Erection All Risks insurance",
            "",
            "Dear Sir,",
            "We are setting up a 30 MW captive gas turbine power plant at our works in Jamshedpur",
            "(PIN 831001). The completely erected value of the plant is estimated at Rs. 96 Crores.",
            "Erection will take 16 months including a testing period of 2 months. The site is fully",
            "fenced and has a hydrant system. We request your terms for Erection All Risks cover with",
            "third party liability of Rs. 1 Crore any one accident.",
            "Yours faithfully,",
            "Ironvale Alloys Ltd",
        ]
    )
    return Submission(
        name="EAR gas turbine plant: request letter only, all facts in running prose (PDF)",
        policy_type="EAR",
        documents=(("request_letter.pdf", "RFQ", build_pdf([letter])),),
        expected={},
        known_unread=(
            "insured",
            "project_description",
            "project_location",
            "pincode",
            "sum_insured",
            "project_duration",
            "testing_period",
            "third_party_liability",
        ),
        must_stay_empty=("contract_value", "cpm", "customs_duty", "air_freight"),
    )


_FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _as_pdf(source: Submission, fixture: str, name: str) -> Submission:
    """The same proposal form saved as PDF. The fixture was made from the Word form with LibreOffice."""
    _filename, kind, _data = source.documents[0]
    return Submission(
        name=name,
        policy_type=source.policy_type,
        documents=(("proposal_form.pdf", kind, (_FIXTURES / fixture).read_bytes()),),
        expected=source.expected,
        expected_conflicts=source.expected_conflicts,
        must_stay_empty=source.must_stay_empty,
        notes=source.notes,
    )


@lru_cache(maxsize=1)
def submissions() -> tuple[Submission, ...]:
    tower = _car_tower()
    compressors = _ear_compressors()
    return (
        tower,
        compressors,
        _as_pdf(tower, "car_tower_proposal_form.pdf", "CAR residential tower: the tariff proposal form saved as PDF"),
        _as_pdf(compressors, "ear_compressor_proposal_form.pdf", "EAR air compressor station: the tariff proposal form saved as PDF"),
        _car_road(),
        _ear_transformers(),
        _car_untidy(),
        _blank_forms(),
        _letter_only(),
    )
