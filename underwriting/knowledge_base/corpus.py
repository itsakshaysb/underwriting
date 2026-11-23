"""The documents that guidance is retrieved from: the two tariffs and a company's own guidelines and treaties.

Company documents are read from a folder on the machine the application runs on. They are never copied anywhere
else by this module. With no folder configured, a fictional sample shipped with the application is used, and
every clause from it is labelled as such.

    UNDERWRITING_COMPANY_KNOWLEDGE=/path/to/folder   use that folder
    UNDERWRITING_COMPANY_KNOWLEDGE=none              use no company documents
    (unset)                                          ./company-knowledge if it exists, else the fictional sample
"""

import json
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

SAMPLE_DIR = Path(__file__).resolve().parent / "sample"
_REPO = Path(__file__).resolve().parent.parent.parent
_HEADING = re.compile(r"^(#{1,4})\s+(.*\S)\s*$")
_NUMBER = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+(.*)$")
_SCOPE = re.compile(r"\s*\[(CAR|EAR)\]\s*$")


@dataclass(frozen=True)
class Clause:
    clause_id: str
    source: str
    title: str
    section: str
    text: str
    policy: str
    kind: str
    confidential: bool
    fictional: bool
    page: int | None = None

    def as_dict(self) -> dict:
        return {
            "clause_id": self.clause_id,
            "source": self.source,
            "title": self.title,
            "section": self.section,
            "page": self.page,
            "policy": self.policy,
            "kind": self.kind,
            "confidential": self.confidential,
            "fictional": self.fictional,
        }


def company_dir() -> Path | None:
    chosen = os.environ.get("UNDERWRITING_COMPANY_KNOWLEDGE", "").strip()
    if chosen.lower() == "none":
        return None
    if chosen:
        return Path(chosen)
    local = Path("company-knowledge")
    return local if local.is_dir() else SAMPLE_DIR


def _front_matter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    meta = {}
    for line in text[3:end].splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip().lower()] = value.strip()
    return meta, text[end + 4 :]


def _flag(value: str | None) -> bool:
    return (value or "").strip().lower() in ("yes", "true", "1")


_NUMBERED_HEADING = re.compile(r"^(\d+(?:\.\d+){0,3})\.?\s+([A-Z][^.:;]{1,80})$")
COMPANY_SUFFIXES = (".md", ".txt", ".docx", ".pdf")


def _docx_text(path: Path) -> str:
    """A Word document as marked text: a "Heading N" paragraph becomes N hash marks, a table row one line."""
    import docx

    document = docx.Document(str(path))
    lines: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            lines.append("")
            continue
        style = paragraph.style.name if paragraph.style is not None else ""
        level = re.match(r"Heading (\d)", style)
        if style == "Title":
            lines.append(f"# {text}")
        elif level:
            lines.append(f"{'#' * (int(level.group(1)) + 1)} {text}")
        else:
            lines.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = [" ".join(cell.text.split()) for cell in row.cells]
            lines.append(" | ".join(dict.fromkeys(cell for cell in cells if cell)))
    return "\n".join(lines)


def _pdf_text(path: Path) -> str:
    """A PDF as marked text. Numbered headings such as "4.1 Testing period" mark the clauses; without them,
    each page is one clause."""
    from pypdf import PdfReader

    pages = [page.extract_text() or "" for page in PdfReader(str(path)).pages]
    marked: list[str] = []
    headings = 0
    for text in pages:
        for line in text.splitlines():
            stripped = " ".join(line.split())
            found = _NUMBERED_HEADING.match(stripped)
            if found:
                depth = found.group(1).count(".") + 2
                marked.append(f"{'#' * depth} {found.group(1)} {found.group(2)}")
                headings += 1
            else:
                marked.append(stripped)
    if headings:
        return "\n".join(marked)
    return "\n".join(f"## Page {number}\n{text}" for number, text in enumerate(pages, start=1))


def _catalog(root: Path) -> dict:
    path = root / "catalog.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def read_company_file(path: Path, root: Path) -> list[Clause]:
    """Split a company document into clauses at its lowest-level headings.

    Markdown and text files may start with a header of title, kind, prefix, policy, and confidential. Word and
    PDF files take the same settings from catalog.json in the folder, keyed by file name. A document that does
    not say otherwise is treated as confidential.
    """
    suffix = path.suffix.lower()
    if suffix == ".docx":
        meta, body = {}, _docx_text(path)
    elif suffix == ".pdf":
        meta, body = {}, _pdf_text(path)
    else:
        meta, body = _front_matter(path.read_text(encoding="utf-8"))
    listed = _catalog(root).get(str(path.relative_to(root)), {})
    meta = {**{key.lower(): str(value) for key, value in listed.items()}, **meta}
    title = meta.get("title", path.stem)
    prefix = meta.get("prefix", re.sub(r"[^A-Z0-9]", "", path.stem.upper())[:6] or "DOC")
    default_policy = meta.get("policy", "BOTH").upper()
    kind = meta.get("kind", "GUIDELINE").upper()
    clauses: list[Clause] = []
    trail: dict[int, tuple[str, str]] = {}
    current: tuple[int, str, str] | None = None
    lines: list[str] = []

    def close() -> None:
        if current is None:
            return
        text = " ".join(" ".join(lines).split())
        if not text:
            return
        level, number, heading = current
        if level == 1:
            return
        scope = default_policy
        for depth in sorted(trail):
            if depth <= level and trail[depth][1] in ("CAR", "EAR"):
                scope = trail[depth][1]
        parents = [trail[depth][0] for depth in sorted(trail) if depth < level]
        slug = number or re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")[:40]
        clauses.append(
            Clause(
                clause_id=f"{prefix}-{slug}",
                source=str(path.relative_to(root)),
                title=title,
                section=" > ".join(parents + [f"{number} {heading}".strip()]),
                text=text,
                policy=scope,
                kind=kind,
                confidential=_flag(meta.get("confidential", "yes")),
                fictional=_flag(meta.get("fictional")),
            )
        )

    for line in body.splitlines():
        found = _HEADING.match(line)
        if found is None:
            lines.append(line)
            continue
        close()
        level = len(found.group(1))
        heading = found.group(2)
        scope_tag = _SCOPE.search(heading)
        scope = scope_tag.group(1) if scope_tag else ""
        heading = _SCOPE.sub("", heading)
        numbered = _NUMBER.match(heading)
        number, name = (numbered.group(1), numbered.group(2)) if numbered else ("", heading)
        for depth in [depth for depth in trail if depth >= level]:
            del trail[depth]
        trail[level] = (f"{number} {name}".strip(), scope)
        current = (level, number, name)
        lines = []
    close()
    return clauses


def load_company(folder: Path | None) -> tuple[Clause, ...]:
    if folder is None or not folder.is_dir():
        return ()
    clauses: list[Clause] = []
    for path in sorted(folder.rglob("*")):
        if path.suffix.lower() in COMPANY_SUFFIXES and path.is_file():
            clauses.extend(read_company_file(path, folder))
    return tuple(clauses)


def load_tariff() -> tuple[Clause, ...]:
    """One clause per page of each converted tariff, where the converted pages are present."""
    clauses: list[Clause] = []
    for policy in ("CAR", "EAR"):
        path = _REPO / "knowledge" / "tariff" / policy / "pages.json"
        if not path.is_file():
            continue
        pages = json.loads(path.read_text(encoding="utf-8"))["pages"]
        for number, text in enumerate(pages, start=1):
            flat = " ".join(text.split())
            if len(flat) < 80:
                continue
            clauses.append(
                Clause(
                    clause_id=f"{policy}-TARIFF-p{number}",
                    source=f"master-files/{policy}.DOC",
                    title=f"{policy} tariff",
                    section=f"page {number}",
                    text=flat,
                    policy=policy,
                    kind="TARIFF",
                    confidential=False,
                    fictional=False,
                    page=number,
                )
            )
    return tuple(clauses)


@lru_cache(maxsize=8)
def _corpus(folder: str | None) -> tuple[Clause, ...]:
    return load_tariff() + load_company(Path(folder) if folder else None)


def corpus() -> tuple[Clause, ...]:
    folder = company_dir()
    return _corpus(str(folder) if folder else None)


def company_rules() -> dict | None:
    folder = company_dir()
    if folder is None:
        return None
    path = folder / "company_rules.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
