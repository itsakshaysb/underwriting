import html

from underwriting.document_intelligence.models import CaseAnalysis, Fact, FieldStatus, ParseStatus
from underwriting.document_intelligence.values import format_value

_ATTENTION = (
    ParseStatus.EXTRACTION_FAILED,
    ParseStatus.UNSUPPORTED,
    ParseStatus.EMPTY,
)


def analysis_html(analysis: CaseAnalysis) -> str:
    missing = _field_labels(analysis, FieldStatus.NOT_PROVIDED)
    conflicts = _field_labels(analysis, FieldStatus.CONFLICT)
    reviews = _field_labels(analysis, FieldStatus.NEEDS_REVIEW)
    failures = _failures(analysis)
    fields = "\n".join(_field_html(name, label, fact) for name, label, fact in analysis.risk.named_fields())
    documents = "\n".join(_document_html(item) for item in analysis.documents)
    return f"""<section id="analysis">
<p id="analysis-policy">{html.escape(analysis.policy_type)}</p>
<h3>Parsing failures</h3>
{_items("parsing-failures", failures)}
<h3>Conflicts</h3>
{_items("conflicts", conflicts)}
<h3>Missing fields</h3>
{_items("missing-fields", missing)}
<h3>Needs review</h3>
{_items("needs-review", reviews)}
<h3>Parsing summary</h3>
{documents}
<h3>Structured risk</h3>
<div id="structured-risk">
{fields}
</div>
</section>
"""


def _field_labels(analysis: CaseAnalysis, status: FieldStatus) -> list[str]:
    return [label for _name, label, fact in analysis.risk.named_fields() if fact.status is status]


def _failures(analysis: CaseAnalysis) -> list[str]:
    rows = []
    for item in analysis.documents:
        if item.parse_status not in _ATTENTION:
            continue
        message = item.message or item.parse_status.value
        rows.append(f"{item.filename}: {item.parse_status.value} {message}")
    return rows


def _items(element_id: str, labels: list[str]) -> str:
    if not labels:
        return f'<ul id="{element_id}"><li>None</li></ul>'
    body = "\n".join(f"<li>{html.escape(label)}</li>" for label in labels)
    return f'<ul id="{element_id}">\n{body}\n</ul>'


def _document_html(item) -> str:
    pages = "\n".join(f"<li>{html.escape(_page_line(page))}</li>" for page in item.pages)
    sheets = ""
    if item.sheets:
        listed = ", ".join(item.sheets)
        sheets = f'<p class="sheet-names">{html.escape(listed)}</p>'
    discrepancy = ""
    if item.classification.discrepancy:
        text = (
            f"Manual type {item.manual_type} kept. "
            f"Automatic classification {item.classification.classified_type}."
        )
        discrepancy = f'<p class="classification-discrepancy">{html.escape(text)}</p>'
    confidence = ""
    if item.classification.heuristic_confidence is not None:
        confidence = (
            '<p class="classification-confidence">heuristic confidence '
            f"{item.classification.heuristic_confidence:.2f}</p>"
        )
    message = f"<p>{html.escape(item.message)}</p>" if item.message else ""
    page_list = f"<ul>{pages}</ul>" if pages else ""
    return f"""<article class="parsed-document" data-document-id="{html.escape(item.document_id)}">
<p>{html.escape(item.filename)}</p>
<p class="parse-status">{item.parse_status.value}</p>
{message}
<p class="manual-type">{html.escape(item.manual_type)}</p>
<p class="classification-status">{html.escape(item.classification.classified_type)}</p>
<p class="classification-outcome">{item.classification.status.value}</p>
{confidence}
{discrepancy}
{sheets}
{page_list}
</article>
"""


def _page_line(page) -> str:
    if page.text_missing:
        return f"Page {page.page}: text missing. OCR is not used."
    excerpt = " ".join(page.text.split())[:400]
    return f"Page {page.page}: {excerpt}"


def _field_html(name: str, label: str, fact: Fact) -> str:
    confidence = ""
    if fact.status is FieldStatus.EXTRACTED and fact.heuristic_confidence is not None:
        confidence = (
            f'<p class="heuristic-confidence">heuristic confidence {fact.heuristic_confidence:.2f}</p>'
        )
    alternatives = _alternatives(fact)
    return f"""<article class="risk-field" data-field="{html.escape(name)}">
<h3>{html.escape(label)}</h3>
<p class="field-status">{fact.status.value}</p>
<p class="field-value">{html.escape(_shown(fact))}</p>
{confidence}
{_evidence_list(fact.evidence)}
{alternatives}
</article>
"""


def _shown(fact: Fact) -> str:
    if fact.status is FieldStatus.EXTRACTED and fact.value is not None:
        return format_value(fact.value)
    if fact.status is FieldStatus.NOT_PROVIDED:
        return "Not provided"
    if fact.status is FieldStatus.CONFLICT:
        return "Not selected"
    return "Not settled"


def _alternatives(fact: Fact) -> str:
    if not fact.alternatives:
        return ""
    items = []
    for alternative in fact.alternatives:
        value = html.escape(format_value(alternative.value))
        items.append(
            f'<li><span class="alternative-value">{value}</span>{_evidence_list(alternative.evidence)}</li>'
        )
    return '<ul class="alternatives">' + "".join(items) + "</ul>"


def _evidence_list(evidence) -> str:
    if not evidence:
        return ""
    items = "\n".join(f"<li>{html.escape(_evidence_line(item))}</li>" for item in evidence)
    return f'<ul class="evidence">\n{items}\n</ul>'


def _evidence_line(item) -> str:
    parts = [item.filename, item.document_type]
    if item.page is not None:
        parts.append(f"page {item.page}")
    if item.sheet:
        parts.append(f"sheet {item.sheet}")
    if item.cell:
        parts.append(f"cell {item.cell}")
    if item.paragraph is not None:
        parts.append(f"paragraph {item.paragraph}")
    if item.table:
        parts.append(item.table)
    if item.section:
        parts.append(item.section)
    return f"{', '.join(parts)}: {item.excerpt}"
