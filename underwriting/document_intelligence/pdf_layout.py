"""Rebuild table rows from the layout text of a PDF page, for proposal forms that were saved as PDF.

pypdf's layout mode keeps text in its columns. A row is a block of lines between blank lines, and a column is a
run of text that starts at about the same position on several lines. A cell can hold blank lines, and a row can
break across a page, so a block is joined to the one before it when it plainly continues it:

- its question cell is empty and another cell has text;
- its question cell starts in lower case, and not as a list marker such as "a)";
- the block before it holds only the start of a known question.

A word longer than its column is broken across lines, so a fragment that fills the column and is followed by a
lower-case fragment is joined to it without a space.

The rows are used only when they hold enough of the questions printed on the tariff proposal forms. A page of
ordinary text gives nothing here.
"""

import re
from dataclasses import dataclass

from underwriting.document_intelligence.models import Cell, Table
from underwriting.document_intelligence.proposal_form import opens_question, question_prefix, read_form

_SEGMENT = re.compile(r"\S+(?: \S+)*")
_TOLERANCE = 2
_MARKER = re.compile(r"^(?:[a-z]{1,2}|[ivx]{1,4})\)", re.IGNORECASE)


@dataclass
class _Block:
    page: int
    question_column: int
    cells: list[list[str]]


def _segments(line: str) -> list[tuple[int, str]]:
    return [(found.start(), found.group(0)) for found in _SEGMENT.finditer(line)]


def _columns(lines: list[str]) -> list[int]:
    """Every distinct start position on the page. A cell such as "from" can stand alone in its column."""
    starts = sorted({start for line in lines for start, _text in _segments(line)})
    merged: list[int] = []
    for start in starts:
        if merged and start - merged[-1] <= _TOLERANCE:
            continue
        merged.append(start)
    return merged


def _column_of(start: int, columns: list[int]) -> int:
    chosen = 0
    for index, column in enumerate(columns):
        if column <= start + _TOLERANCE:
            chosen = index
    return chosen


def _join(fragments: list[str], width: int) -> str:
    text = ""
    for fragment in fragments:
        if not text:
            text = fragment
            continue
        last_line_is_one_word = " " not in fragment_tail(text)
        broken = last_line_is_one_word and len(fragment_tail(text)) >= width and fragment[:1].islower()
        text = f"{text}{fragment}" if broken else f"{text}\n{fragment}"
    return text


def fragment_tail(text: str) -> str:
    return text.rsplit("\n", 1)[-1]


def _page_blocks(text: str, page: int) -> tuple[list[_Block], list[int]]:
    lines = text.splitlines()
    content = [line for line in lines if line.strip()]
    columns = _columns(content)
    if len(columns) < 2:
        return [], [0]
    groups: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        if line.strip():
            current.append(line)
        elif current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    raw: list[list[list[str]]] = []
    widths = [0] * len(columns)
    for group in groups:
        cells: list[list[str]] = [[] for _ in columns]
        for line in group:
            for start, fragment in _segments(line):
                index = _column_of(start, columns)
                cells[index].append(fragment)
                widths[index] = max(widths[index], len(fragment))
        raw.append(cells)
    # Each cell is joined with this page's column widths before a block can be carried onto another page.
    blocks = [
        _Block(page, 0, [[_join(fragments, widths[index])] if fragments else [] for index, fragments in enumerate(cells)])
        for cells in raw
    ]
    votes: dict[int, int] = {}
    for block in blocks:
        for index, fragments in enumerate(block.cells):
            if opens_question(" ".join(fragments)):
                votes[index] = votes.get(index, 0) + 1
                break
    if votes:
        question_column = max(votes, key=votes.get)
    else:
        # No known question starts on this page: take the leftmost column that has text in most rows.
        filled = [sum(1 for block in blocks if block.cells[index]) for index in range(len(columns))]
        question_column = next((index for index, count in enumerate(filled) if count * 2 >= len(blocks)), 0)
    for block in blocks:
        block.question_column = question_column
    return blocks, widths


def _question_text(block: _Block) -> str:
    if block.question_column >= len(block.cells):
        return ""
    return " ".join(block.cells[block.question_column]).strip()


def _continues(previous: _Block, block: _Block) -> bool:
    question = _question_text(block)
    others = any(fragments for index, fragments in enumerate(block.cells) if index != block.question_column)
    if not question:
        return others
    if opens_question(question):
        return False
    if question_prefix(_question_text(previous)):
        return True
    return question[:1].islower() and not _MARKER.match(question) and not others


def _absorb(previous: _Block, block: _Block) -> None:
    offset = previous.question_column - block.question_column
    for index, fragments in enumerate(block.cells):
        target = index + offset
        if target < 0:
            target = 0
        while target >= len(previous.cells):
            previous.cells.append([])
        previous.cells[target].extend(fragments)


def form_tables(pages: list[tuple[int, str]]) -> list[Table]:
    """A proposal form rebuilt from the pages' layout text, or nothing when the pages do not hold one."""
    merged: list[_Block] = []
    for number, text in pages:
        blocks, _widths = _page_blocks(text, number)
        for block in blocks:
            if merged and _continues(merged[-1], block):
                _absorb(merged[-1], block)
            else:
                merged.append(block)
    if not merged:
        return []
    rows = []
    for row_number, block in enumerate(merged, start=1):
        cells = []
        for index, fragments in enumerate(block.cells):
            joined = " ".join(fragments).replace("\n", " ")
            cells.append(Cell(" ".join(joined.split()), f"page {block.page}, row {row_number}, column {index + 1}", None))
        rows.append(tuple(cells))
    table = Table(f"PDF form from page {merged[0].page}", None, tuple(rows))
    return [table] if read_form(table.rows) is not None else []
