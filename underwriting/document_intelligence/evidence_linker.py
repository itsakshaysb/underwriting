from underwriting.document_intelligence.models import Evidence, Location
from underwriting.models import Document


def link_evidence(document: Document, location: Location, excerpt: str) -> Evidence:
    return Evidence(
        document_id=document.document_id,
        filename=document.filename,
        document_type=document.document_type.value,
        page=location.page,
        sheet=location.sheet,
        cell=location.cell,
        paragraph=location.paragraph,
        table=location.table,
        section=location.section,
        excerpt=" ".join(excerpt.split())[:240],
    )
