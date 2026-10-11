from underwriting.document_intelligence.models import Cell, Table


def table_from_rows(
    reference: str,
    sheet: str | None,
    rows: list[list[Cell]],
    section: str | None = None,
) -> Table | None:
    kept = [tuple(row) for row in rows if any(cell.text.strip() for cell in row)]
    if not kept:
        return None
    return Table(reference, sheet, tuple(kept), section)
