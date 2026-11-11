"""Which of the documents an underwriter generally asks for are on the case.

The list is taken from the 'EAR Doc' and 'CAR Document' sheets of the supplied workbook. Only the items that
correspond to a document type of this application can be checked.
"""

from dataclasses import dataclass

from underwriting.models import Case, DocumentType

SOURCE = "master-files/EAR CAR Addons EQ Rate.xlsx"
_CHECKABLE = {
    "EAR": (
        (DocumentType.PROPOSAL, "Duly completed proposal form", "EAR Doc!A7"),
        (DocumentType.RFQ, "Request for quotation / tender specifications", "EAR Doc!A8"),
        (DocumentType.BOQ, "Bill of quantities and itemised equipment lists", "EAR Doc!A12"),
        (DocumentType.SCHEDULE, "Project bar chart / Gantt schedule", "EAR Doc!A20"),
        (DocumentType.CONTRACT, "Principal-contractor agreement", "EAR Doc!A21"),
        (DocumentType.ENGINEERING_REPORT, "Geotechnical / soil investigation reports", "EAR Doc!A26"),
    ),
    "CAR": (
        (DocumentType.CONTRACT, "Main construction contract", "CAR Document!A7"),
        (DocumentType.PROPOSAL, "Duly completed CAR proposal form", "CAR Document!A8"),
        (DocumentType.BOQ, "Priced bill of quantities", "CAR Document!A12"),
        (DocumentType.SCHEDULE, "Project bar chart / Gantt schedule", "CAR Document!A13"),
        (DocumentType.ENGINEERING_REPORT, "Geotechnical and soil investigation report", "CAR Document!A17"),
    ),
}
_NOT_CHECKABLE = {
    "EAR": (
        "Site layout plan and plot drawings (EAR Doc!A25)",
        "Hydrological and meteorological data (EAR Doc!A27)",
        "Contractor track record (EAR Doc!A31)",
        "Health, safety and environment plan (EAR Doc!A32)",
        "Method statement (EAR Doc!A33)",
    ),
    "CAR": (
        "Site layout plan and architectural drawings (CAR Document!A18)",
        "Surrounding property survey (CAR Document!A19)",
        "Hydrological and meteorological data (CAR Document!A23)",
        "Health, safety and environment plan (CAR Document!A24)",
        "Method statement for critical works (CAR Document!A25)",
    ),
}


@dataclass(frozen=True)
class DocumentChecklist:
    present: tuple[str, ...]
    missing: tuple[str, ...]
    not_checkable: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "present": list(self.present),
            "missing": list(self.missing),
            "not_checkable_by_document_type": list(self.not_checkable),
            "source": SOURCE,
        }


def check_documents(case: Case) -> DocumentChecklist:
    policy = case.policy_type.value
    held = {document.document_type for document in case.documents}
    present = []
    missing = []
    for kind, label, cell in _CHECKABLE.get(policy, ()):
        (present if kind in held else missing).append(f"{label} ({cell})")
    return DocumentChecklist(tuple(present), tuple(missing), _NOT_CHECKABLE.get(policy, ()))
