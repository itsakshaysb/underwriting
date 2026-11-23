import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from underwriting.chair.report import summary_html
from underwriting.document_intelligence.models import FieldStatus
from underwriting.document_intelligence.report import analysis_html
from underwriting.document_intelligence.values import format_value
from underwriting.manual_inputs import FIELDS
from underwriting.tariff_engine.report import tariff_html
from underwriting.tariff_engine.schedule import load_schedule, suggest_items
from underwriting.models import USER_POLICY_TYPES, DecisionOutcome, DocumentType, PolicyType
from underwriting.store import CaseNotFound, CaseStore, FileTooLarge, RejectedUpload, accepted_filename


def serve(store: CaseStore, host: str, port: int) -> ThreadingHTTPServer:
    handler = _handler(store)
    server = ThreadingHTTPServer((host, port), handler)
    server.store = store
    return server


def _handler(store: CaseStore):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/":
                self._send(200, home_page(store))
                return
            case_id = _case_id(path)
            if case_id is not None and path == f"/cases/{case_id}":
                try:
                    case = store.get_case(case_id)
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                self._send(
                    200,
                    case_page(
                        case,
                        store.get_analysis(case_id),
                        store.get_tariff(case_id),
                        manual=store.get_manual(case_id),
                        manual_errors=store.take_manual_errors(case_id),
                        summary=store.get_summary(case_id),
                        proposals=store.get_proposals(case_id),
                        prose_enabled=store.prose_reading_enabled(),
                        council=store.get_council(case_id),
                        council_available=store.council_available(),
                    ),
                )
                return
            if case_id is not None and path == f"/cases/{case_id}/report":
                try:
                    case = store.get_case(case_id)
                    summary = store.get_summary(case_id)
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                if summary is None:
                    self._send(404, "run the underwriting summary before opening the report")
                    return
                self._send(200, report_page(case, store.get_analysis(case_id), summary, store.get_council(case_id)))
                return
            if case_id is not None and path == f"/cases/{case_id}/summary.json":
                try:
                    summary = store.get_summary(case_id)
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                if summary is None:
                    self._send(404, "the underwriting summary has not been run")
                    return
                self._send_json(summary.as_dict())
                return
            self._send(404, "not found")

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            content_type = self.headers.get("Content-Type", "")
            if path == "/cases":
                fields = parse_qs(body.decode("utf-8", "replace"))
                raw = fields.get("policy_type", [""])[0]
                try:
                    policy = PolicyType(raw)
                    case = store.create_case(policy)
                except (ValueError, RejectedUpload):
                    self._send(400, "policy type must be CAR or EAR")
                    return
                self._redirect(f"/cases/{case.case_id}")
                return
            case_id = _case_id(path)
            if case_id is not None and path == f"/cases/{case_id}/documents":
                try:
                    parts = parse_multipart(content_type, body)
                    document_type = DocumentType(_field(parts, "document_type"))
                    files = _files(parts, "file")
                    store.get_case(case_id)
                    for filename, data in files:
                        accepted_filename(filename, data)
                        if len(data) > store.max_upload_bytes:
                            raise FileTooLarge(f"{filename} exceeds the upload limit")
                    for filename, data in files:
                        store.add_document(case_id, filename, document_type, data)
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                except FileTooLarge as error:
                    self._send(400, str(error))
                    return
                except (ValueError, RejectedUpload, KeyError):
                    self._send(400, "file must be a PDF, DOC, DOCX, or XLSX with a document type")
                    return
                self._redirect(f"/cases/{case_id}")
                return
            if case_id is not None and path == f"/cases/{case_id}/analysis":
                try:
                    store.analyze(case_id)
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                self._redirect(f"/cases/{case_id}")
                return
            if case_id is not None and path == f"/cases/{case_id}/inputs":
                fields = parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True)
                form = {name: values[0] for name, values in fields.items()}
                try:
                    store.set_manual(case_id, form)
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                self._redirect(f"/cases/{case_id}")
                return
            if case_id is not None and path == f"/cases/{case_id}/proposals":
                try:
                    store.run_proposals(case_id)
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                self._redirect(f"/cases/{case_id}")
                return
            if case_id is not None and path == f"/cases/{case_id}/proposals/accept":
                fields = parse_qs(body.decode("utf-8", "replace"))
                try:
                    store.accept_proposal(case_id, int(fields.get("index", ["-1"])[0]))
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                except (ValueError, RejectedUpload) as error:
                    self._send(400, str(error) or "that proposal cannot be accepted")
                    return
                self._redirect(f"/cases/{case_id}")
                return
            if case_id is not None and path == f"/cases/{case_id}/council":
                try:
                    store.run_council(case_id)
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                except RejectedUpload as error:
                    self._send(400, str(error))
                    return
                self._redirect(f"/cases/{case_id}")
                return
            if case_id is not None and path == f"/cases/{case_id}/decision":
                fields = parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True)
                try:
                    store.record_decision(
                        case_id,
                        fields.get("outcome", [""])[0],
                        fields.get("reviewer", [""])[0],
                        fields.get("notes", [""])[0],
                    )
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                except RejectedUpload as error:
                    self._send(400, str(error))
                    return
                self._redirect(f"/cases/{case_id}")
                return
            if case_id is not None and path == f"/cases/{case_id}/underwriting":
                try:
                    store.run_underwriting(case_id)
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                self._redirect(f"/cases/{case_id}")
                return
            if case_id is not None and path == f"/cases/{case_id}/tariff":
                try:
                    store.evaluate_tariff(case_id)
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                self._redirect(f"/cases/{case_id}")
                return
            self._send(404, "not found")

        def log_message(self, fmt: str, *args) -> None:
            return

        def _redirect(self, location: str) -> None:
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _send_json(self, body: dict) -> None:
            payload = json.dumps(body, indent=2, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _send(self, status: int, text: str) -> None:
            payload = text.encode("utf-8")
            self.send_response(status)
            kind = "text/html; charset=utf-8" if text.startswith("<!") else "text/plain; charset=utf-8"
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return Handler


def home_page(store: CaseStore) -> str:
    options = "\n".join(
        f'<label><input type="radio" name="policy_type" value="{item.value}" required> {item.value}</label>'
        for item in USER_POLICY_TYPES
    )
    cases = store.list_cases()
    by_status: dict[str, int] = {}
    for case in cases:
        by_status[case.status.value] = by_status.get(case.status.value, 0) + 1
    tiles = [
        ("Cases", len(cases), "count-total"),
        ("CAR", sum(1 for case in cases if case.policy_type is PolicyType.CAR), "count-car"),
        ("EAR", sum(1 for case in cases if case.policy_type is PolicyType.EAR), "count-ear"),
        ("Awaiting review", by_status.get("UNDERWRITING_REVIEW", 0), "count-review"),
        ("Referred", by_status.get("REFERRED", 0), "count-referred"),
        ("Completed", by_status.get("COMPLETED", 0), "count-completed"),
    ]
    tile_html = "".join(
        f'<div class="tile"><span class="tile-number" id="{element}">{number}</span><span>{html.escape(label)}</span></div>'
        for label, number, element in tiles
    )
    rows = "\n".join(
        "<tr>"
        f'<td><a href="/cases/{html.escape(case.case_id)}">{html.escape(case.case_id[:8])}</a></td>'
        f"<td>{case.policy_type.value}</td>"
        f"<td>{case.status.value}</td>"
        f"<td>{html.escape(case.headline.get('insured', ''))}</td>"
        f"<td>{html.escape(case.headline.get('principal', ''))}</td>"
        f"<td>{html.escape(case.headline.get('summary_status', ''))}</td>"
        f"<td>{html.escape(case.headline.get('premium_total', ''))}</td>"
        f"<td>{html.escape(case.decision.outcome.value if case.decision else '')}</td>"
        f"<td>{len(case.documents)}</td>"
        f"<td>{_timestamp(case.updated_at)}</td>"
        "</tr>"
        for case in reversed(cases)
    )
    table = (
        '<table id="cases"><tr><th>Case</th><th>Policy</th><th>Status</th><th>Insured</th><th>Principal</th><th>Summary</th>'
        f"<th>Indicative total</th><th>Decision</th><th>Documents</th><th>Updated</th></tr>{rows}</table>"
        if cases
        else '<p id="cases">No cases yet.</p>'
    )
    return _page(
        "Underwriting cases",
        f"""<p class="eyebrow">Contractor’s All Risks and Erection All Risks</p>
<h1>CAR / EAR underwriting workbench</h1>
<p class="lede">One case file for each submission. The underwriter decides.</p>
<div id="dashboard">{tile_html}</div>
<section class="panel">
<h2>New case</h2>
<form method="post" action="/cases">
{options}
<button type="submit">Create case</button>
</form>
</section>
<section class="panel">
<h2>Cases</h2>
{table}
</section>""",
    )


def _page(title: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>{STYLE}</head>
<body>
<header class="nav">
<a class="mark" href="/">Underwriting</a>
<a href="/">Cases</a>
</header>
<main>
{body}
</main>
</body>
</html>
"""


STYLE = """<style>
:root { color-scheme: light; }
* { box-sizing: border-box; }
html { background: #f5f5f7; }
body {
  margin: 0; background: #f5f5f7; color: #1d1d1f;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  font-size: 17px; line-height: 1.47;
  -webkit-font-smoothing: antialiased;
}
.nav {
  position: sticky; top: 0; z-index: 20;
  display: flex; align-items: center; justify-content: space-between;
  height: 48px; padding: 0 22px;
  background: rgba(251, 251, 253, 0.82);
  backdrop-filter: saturate(180%) blur(20px);
  border-bottom: 1px solid rgba(0, 0, 0, 0.08);
}
.mark { color: #1d1d1f; text-decoration: none; font-weight: 600; letter-spacing: -0.02em; }
.nav a { color: #1d1d1f; text-decoration: none; font-size: 12px; }
main { max-width: 1060px; margin: 0 auto; padding: 48px 22px 80px; }
h1 { font-size: 48px; line-height: 1.08; font-weight: 600; letter-spacing: -0.03em; margin: 0 0 8px; }
h2 { font-size: 28px; line-height: 1.14; font-weight: 600; letter-spacing: -0.02em; margin: 0 0 16px; border: 0; padding: 0; scroll-margin-top: 72px; }
h3 { font-size: 21px; font-weight: 600; letter-spacing: -0.015em; margin: 28px 0 8px; }
h4 { font-size: 17px; font-weight: 600; margin: 20px 0 6px; }
p { margin: 0.4rem 0 0.8rem; }
a { color: #0066cc; }
.eyebrow { margin: 0; color: #6e6e73; font-size: 14px; }
.lede { margin: 0 0 28px; max-width: 34rem; color: #6e6e73; font-size: 21px; line-height: 1.38; letter-spacing: -0.016em; }
.panel { background: #fff; border-radius: 18px; padding: 28px 28px 22px; margin: 18px 0; }
.case-hero { margin-bottom: 8px; }
.case-hero p { margin: 0 0 6px; color: #6e6e73; font-size: 14px; }
.case-hero #case-id, .case-hero #policy-type, .case-hero #case-status { color: #1d1d1f; font-weight: 600; }
#dashboard { display: flex; flex-wrap: wrap; gap: 12px; margin: 8px 0 28px; }
.tile { background: #fff; border-radius: 18px; padding: 18px 20px 16px; min-width: 132px; }
.tile-number { display: block; font-size: 40px; line-height: 1; font-weight: 600; letter-spacing: -0.03em; }
.tile span:last-child { display: block; margin-top: 6px; color: #6e6e73; font-size: 14px; }
button, .nav a.mark { font-family: inherit; }
button {
  appearance: none; border: 0; cursor: pointer;
  background: #0071e3; color: #fff; border-radius: 980px;
  padding: 8px 18px; font-size: 15px; line-height: 1.2;
}
button:hover { background: #0077ed; }
input, select, textarea {
  font: inherit; color: #1d1d1f; background: #fff;
  border: 1px solid #d2d2d7; border-radius: 12px; padding: 8px 12px;
}
textarea { width: 100%; max-width: 40rem; min-height: 6rem; }
label { font-size: 15px; }
#manual-inputs label, #decision-form label { display: grid; grid-template-columns: minmax(10rem, 16rem) 1fr; gap: 12px; align-items: center; margin: 0; padding: 10px 0; border-bottom: 1px solid #f0f0f2; }
#decision-form textarea { grid-column: 2; }
.field-error { color: #bf4800; font-size: 13px; }
#documents { list-style: none; margin: 0 0 18px; padding: 0; }
#documents li { display: grid; grid-template-columns: minmax(0, 1fr) auto auto auto; gap: 16px; align-items: baseline; padding: 14px 0; border-bottom: 1px solid #d2d2d7; }
.document-id, .file-reference { display: none; }
.filename { font-weight: 600; }
.document-type, .uploaded-at, .document-status { color: #6e6e73; font-size: 13px; }
table { width: 100%; border-collapse: collapse; margin: 8px 0 4px; }
#cases { display: block; overflow-x: auto; }
th, td { border: 0; border-bottom: 1px solid #d2d2d7; padding: 14px 10px; text-align: left; vertical-align: top; }
th { color: #6e6e73; font-size: 12px; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase; }
article { border: 0; border-bottom: 1px solid #d2d2d7; border-radius: 0; margin: 0; padding: 16px 0; }
blockquote { margin: 8px 0; padding-left: 14px; border-left: 2px solid #d2d2d7; color: #1d1d1f; }
details { margin-top: 12px; }
@media (max-width: 720px) {
  h1 { font-size: 34px; }
  #manual-inputs label, #decision-form label { grid-template-columns: 1fr; }
  #documents li { grid-template-columns: 1fr; gap: 2px; }
}
@media print {
  .nav, form, .no-print { display: none; }
  html, body { background: #fff; }
  main { max-width: none; padding: 0; }
  .panel { padding: 0; margin: 16px 0; }
}
</style>"""


def manual_form(case, analysis, manual: dict[str, str], errors: dict[str, str]) -> str:
    policy = case.policy_type.value
    rows = []
    for field in FIELDS:
        value = html.escape(manual.get(field.name, ""))
        problem = errors.get(field.name)
        note = f' <span class="field-error">{html.escape(problem)}</span>' if problem else ""
        if field.kind == "choice":
            options = '<option value=""></option>' + "".join(
                f'<option value="{choice}"{" selected" if manual.get(field.name) == choice else ""}>{choice}</option>'
                for choice in field.choices
            )
            control = f'<select name="{field.name}">{options}</select>'
        elif field.kind == "row":
            control = f'<input name="{field.name}" value="{value}" list="schedule-rows" size="14">'
        else:
            control = f'<input name="{field.name}" value="{value}" size="18">'
        rows.append(f"<label>{html.escape(field.label)}{control}{note}</label>")
    schedule = "".join(
        f'<option value="{html.escape(item.item_id)}">{html.escape(item.label)}</option>'
        for item in load_schedule(policy).items
    )
    return f"""<form id="manual-inputs" method="post" action="/cases/{html.escape(case.case_id)}/inputs">
<p>Values entered here are recorded as entered by the underwriter. They are used in place of a value read from
the documents and are never shown as a document fact. Leave a field empty to use the documents.</p>
{"".join(rows)}
<datalist id="schedule-rows">{schedule}</datalist>
<button type="submit">Save entered values</button>
</form>
{_row_suggestions(policy, analysis)}"""


def _row_suggestions(policy: str, analysis) -> str:
    if analysis is None:
        return ""
    words = []
    for name in ("project_type", "project_description"):
        fact = getattr(analysis.risk, name)
        if fact.status is FieldStatus.EXTRACTED:
            words.append(format_value(fact.value))
    found = suggest_items(policy, " ".join(words))
    if not found:
        return ""
    items = "".join(f"<li>{html.escape(item.label)}</li>" for item in found)
    return (
        '<p>Rate schedule rows whose wording is closest to the project type and description. '
        f'These are suggestions only; none is selected.</p><ul id="row-suggestions">{items}</ul>'
    )


def proposals_html(case, proposals, enabled: bool) -> str:
    if not enabled:
        return (
            '<p id="proposals-state">Language-model reading of prose is switched off. '
            "Values written in sentences are entered by hand below.</p>"
        )
    run = f"""<form method="post" action="/cases/{html.escape(case.case_id)}/proposals">
<p>This sends the text of this case's documents to the Anthropic API.</p>
<button type="submit">Read prose with the language model</button>
</form>"""
    if proposals is None:
        return run + '<p id="proposals-state">The language model has not been asked on this case.</p>'
    rows = ""
    for index, item in enumerate(proposals.proposals):
        if item.manual_field:
            action = f"""<form method="post" action="/cases/{html.escape(case.case_id)}/proposals/accept">
<input type="hidden" name="index" value="{index}"><button type="submit">Accept as entered value</button></form>"""
        else:
            action = "For information"
        page = f"page {item.page}" if item.page is not None else ""
        rows += (
            f'<tr class="proposal"><td>{html.escape(item.label)}</td><td>{html.escape(item.shown)}</td>'
            f"<td>{html.escape(item.quote)}</td><td>{html.escape(item.filename)} {page}</td><td>{action}</td></tr>"
        )
    table = (
        '<table id="proposals"><tr><th>Field</th><th>Proposed value</th><th>Quote from the document</th>'
        f"<th>Document</th><th></th></tr>{rows}</table>"
        if rows
        else '<p id="proposals">No proposal was kept.</p>'
    )
    return f"""{run}
<p>Status <span id="proposals-status">{html.escape(proposals.status)}</span>.
<span id="proposals-note">{html.escape(proposals.note)}</span>
Discarded because the quote or value could not be checked: <span id="proposals-discarded">{proposals.discarded}</span>.</p>
{table}"""


def case_page(
    case,
    analysis=None,
    tariff=None,
    manual=None,
    manual_errors=None,
    summary=None,
    proposals=None,
    prose_enabled=False,
    council=None,
    council_available=False,
) -> str:
    types = "\n".join(
        f'<option value="{item.value}">{item.value}</option>' for item in DocumentType
    )
    documents = "\n".join(
        "<li>"
        f'<span class="document-id">{html.escape(document.document_id)}</span> '
        f'<span class="filename">{html.escape(document.filename)}</span> '
        f'<span class="document-type">{document.document_type.value}</span> '
        f'<span class="file-reference">{html.escape(document.file_reference)}</span> '
        f'<span class="uploaded-at">{_timestamp(document.uploaded_at)}</span> '
        f'<span class="document-status">{document.status.value}</span>'
        "</li>"
        for document in case.documents
    )
    return _page(
        f"Case {html.escape(case.case_id)}",
        f"""<header class="case-hero">
<p class="eyebrow">Case <span id="case-id">{html.escape(case.case_id)}</span></p>
<h1><span id="policy-type">{case.policy_type.value}</span></h1>
<p>Status <span id="case-status">{case.status.value}</span></p>
<p>Created <span id="created-at">{_timestamp(case.created_at)}</span></p>
<p>Updated <span id="updated-at">{_timestamp(case.updated_at)}</span></p>
</header>
<section class="panel">
<h2>Documents</h2>
<ul id="documents">{documents}</ul>
<form method="post" action="/cases/{html.escape(case.case_id)}/documents" enctype="multipart/form-data">
<label>Document type <select name="document_type">{types}</select></label>
<label>Files <input type="file" name="file" multiple required></label>
<button type="submit">Upload document</button>
</form>
</section>
<section class="panel">
<h2>Document analysis</h2>
<form method="post" action="/cases/{html.escape(case.case_id)}/analysis">
<button type="submit">Analyze documents</button>
</form>
{analysis_html(analysis) if analysis is not None else '<p id="analysis-state">Analysis has not been run.</p>'}
</section>
<section class="panel">
<h2>Values proposed from prose</h2>
{proposals_html(case, proposals, prose_enabled)}
</section>
<section class="panel">
<h2>Underwriter inputs</h2>
{manual_form(case, analysis, manual or {}, manual_errors or {})}
</section>
<section class="panel">
<h2>Underwriting summary</h2>
<form method="post" action="/cases/{html.escape(case.case_id)}/underwriting">
<button type="submit">Run underwriting</button>
</form>
{summary_html(summary)}
</section>
<section class="panel">
<h2>Language-model council</h2>
{council_html(case, council, council_available, summary)}
</section>
<section class="panel">
{decision_html(case, summary)}
</section>
<section class="panel">
<h2>Tariff evaluation</h2>
<form method="post" action="/cases/{html.escape(case.case_id)}/tariff">
<button type="submit">Run tariff evaluation</button>
</form>
{tariff_html(tariff)}
</section>
<section class="panel">
<h2>History</h2>
{history_html(case)}
</section>""",
    )


def council_findings_html(council) -> str:
    """The council's checked findings. Shown on the case page and in the report."""
    blocks = ""
    for report in council.reports:
        rows = "".join(
            f'<tr class="council-finding"><td>{html.escape(finding.topic)}</td><td>{html.escape(finding.text)}</td>'
            f"<td>{'<br>'.join(html.escape(item) for item in finding.basis)}</td></tr>"
            for finding in report.findings
        )
        table = (
            f"<table><tr><th>Topic</th><th>Finding</th><th>Rests on</th></tr>{rows}</table>"
            if rows
            else "<p>No finding was kept.</p>"
        )
        questions = "".join(f"<li>{html.escape(question)}</li>" for question in report.questions)
        blocks += f"""<section class="council-report" id="council-{report.role.lower()}">
<h4>{html.escape(report.title)}</h4>
<p>Status <span class="council-status">{html.escape(report.status)}</span>.
Dropped because the basis could not be checked: <span class="council-dropped">{report.dropped}</span>.
{html.escape(report.note)}</p>
{table if report.status == "OK" else ""}
{f"<p>Questions</p><ul>{questions}</ul>" if questions else ""}
</section>"""
    chair = council.chair
    chair_html = ""
    if chair is not None:
        def listing(title: str, lines) -> str:
            if not lines:
                return ""
            return f"<p>{title}</p><ul>" + "".join(f"<li>{html.escape(line)}</li>" for line in lines) + "</ul>"

        warning = ""
        if chair.unsupported_figures:
            warning = (
                '<p id="chair-warning"><strong>Check these figures:</strong> '
                f"{html.escape(', '.join(chair.unsupported_figures))} do not appear in the material the chair was given.</p>"
            )
        chair_html = f"""<section class="council-report" id="council-chair">
<h4>Chair</h4>
<p>Status <span id="chair-status">{html.escape(chair.status)}</span>. {html.escape(chair.note)}</p>
{warning}
<p id="chair-summary">{html.escape(chair.summary)}</p>
{listing("Where the sources agree", chair.agreements)}
{listing("Where they differ or something is unresolved", chair.tensions)}
{listing("Questions to ask next", chair.questions)}
</section>"""
    sent = council.sent
    sent_line = ""
    if sent:
        replaced = ", ".join(f"{count} {kind.lower()}" for kind, count in sent["replaced_with_placeholders"].items()) or "nothing"
        sent_line = (
            f'<p id="council-sent">Sent: {len(sent["reports_sent"])} report(s), {sent["company_clauses_sent"]} company '
            f'clause(s), {sent["confidential_clauses_sent"]} of them confidential. Replaced with placeholders first: '
            f"{html.escape(replaced)}.</p>"
        )
    return f"""<p>Council <span id="council-status">{html.escape(council.status)}</span>.
<span id="council-note">{html.escape(council.note)}</span></p>
{sent_line}
{blocks}
{chair_html}"""


def council_html(case, council, available: bool, summary) -> str:
    if not available:
        return '<p id="council-state">The language-model council is switched off.</p>'
    if summary is None:
        return '<p id="council-state">Run the underwriting summary before asking the council.</p>'
    run = f"""<form method="post" action="/cases/{html.escape(case.case_id)}/council">
<p>This sends the case details, the text of inspection and engineering reports, and the retrieved company
clauses to the Anthropic API. Party names and contact details are replaced with placeholders first.</p>
<button type="submit">Ask the council</button>
</form>"""
    if council is None:
        return run + '<p id="council-state">The council has not been asked on this summary.</p>'
    return run + council_findings_html(council)


def decision_html(case, summary) -> str:
    recorded = ""
    if case.decision is not None:
        decision = case.decision
        total = decision.premium_total or "not given"
        recorded = f"""<div id="decision">
<p>Decision <span id="decision-outcome">{decision.outcome.value}</span> by
<span id="decision-reviewer">{html.escape(decision.reviewer)}</span> at
<span id="decision-at">{_timestamp(decision.decided_at)}</span>.</p>
<p>Made on a summary of status {html.escape(decision.summary_status)} with an indicative total of {html.escape(total)}.</p>
<p id="decision-notes">{html.escape(decision.notes)}</p>
</div>"""
    if summary is None:
        form = '<p id="decision-state">Run the underwriting summary to record a decision.</p>'
    else:
        options = "".join(f'<option value="{item.value}">{item.value}</option>' for item in DecisionOutcome)
        form = f"""<form id="decision-form" method="post" action="/cases/{html.escape(case.case_id)}/decision">
<label>Decision <select name="outcome" required><option value=""></option>{options}</select></label>
<label>Reviewer name <input name="reviewer" required size="30"></label>
<label>Notes <textarea name="notes"></textarea></label>
<button type="submit">Record decision</button>
</form>
<p class="no-print"><a id="report-link" href="/cases/{html.escape(case.case_id)}/report">Open the printable report</a></p>"""
    return f"""<h2>Underwriter's decision</h2>
<p>The decision is the underwriter's. The application records it and does not make it.</p>
{recorded}
{form}"""


def history_html(case) -> str:
    if not case.history:
        return '<p id="history">No history.</p>'
    rows = "".join(
        f"<tr><td>{_timestamp(event.at)}</td><td>{html.escape(event.action)}</td><td>{html.escape(event.detail)}</td></tr>"
        for event in case.history
    )
    return f'<table id="history"><tr><th>When</th><th>What</th><th>Detail</th></tr>{rows}</table>'


def report_page(case, analysis, summary, council=None) -> str:
    """One page to print or save as PDF: the case, the decision, the summary, the facts with evidence, the history."""
    documents = "".join(
        f"<tr><td>{html.escape(document.filename)}</td><td>{document.document_type.value}</td>"
        f"<td>{_timestamp(document.uploaded_at)}</td></tr>"
        for document in case.documents
    )
    decision = ""
    if case.decision is None:
        decision = '<p id="report-decision">No decision has been recorded.</p>'
    else:
        recorded = case.decision
        decision = f"""<p id="report-decision">{recorded.outcome.value} by {html.escape(recorded.reviewer)}
at {_timestamp(recorded.decided_at)}.</p><p>{html.escape(recorded.notes)}</p>"""
    facts = analysis_html(analysis) if analysis is not None else "<p>Document analysis is not available.</p>"
    council_block = (
        "<section class=\"panel\"><h2>Language-model council</h2>" + council_findings_html(council) + "</section>"
        if council is not None and council.status != "DISABLED"
        else ""
    )
    return _page(
        f"Underwriting report {html.escape(case.case_id)}",
        f"""<div id="report">
<p class="eyebrow">Underwriting report</p>
<h1>Underwriting report</h1>
<p class="no-print lede"><a href="/cases/{html.escape(case.case_id)}">Back to the case</a>. Use the browser's Print to save as PDF.</p>
<section class="panel">
<table>
<tr><th>Case</th><td>{html.escape(case.case_id)}</td></tr>
<tr><th>Policy type</th><td>{case.policy_type.value}</td></tr>
<tr><th>Insured</th><td>{html.escape(case.headline.get("insured", ""))}</td></tr>
<tr><th>Principal</th><td>{html.escape(case.headline.get("principal", ""))}</td></tr>
<tr><th>Case status</th><td>{case.status.value}</td></tr>
<tr><th>Created</th><td>{_timestamp(case.created_at)}</td></tr>
</table>
</section>
<section class="panel">
<h2>Underwriter's decision</h2>
{decision}
</section>
<section class="panel">
<h2>Underwriting summary</h2>
{summary_html(summary)}
</section>
{council_block}
<section class="panel">
<h2>Documents</h2>
<table><tr><th>File</th><th>Type</th><th>Uploaded</th></tr>{documents}</table>
</section>
<section class="panel">
<h2>Facts read from the documents</h2>
{facts}
</section>
<section class="panel">
<h2>Tariff rules</h2>
{tariff_html(summary.tariff)}
</section>
<section class="panel">
<h2>History</h2>
{history_html(case)}
</section>
</div>""",
    )


def _timestamp(value) -> str:
    return html.escape(value.isoformat(timespec="seconds"))


def _case_id(path: str) -> str | None:
    parts = path.strip("/").split("/")
    if len(parts) >= 2 and parts[0] == "cases" and parts[1]:
        return parts[1]
    return None


def parse_multipart(content_type: str, body: bytes) -> list[tuple[str, str | None, bytes]]:
    marker = content_type.split("boundary=", 1)
    if len(marker) != 2:
        raise RejectedUpload("expected multipart form")
    raw = marker[1].split(";", 1)[0].strip().strip('"')
    if not raw:
        raise RejectedUpload("expected multipart form")
    delimiter = b"--" + raw.encode("utf-8")
    if not body.startswith(delimiter):
        raise RejectedUpload("expected multipart form")
    rest = body[len(delimiter) :]
    parsed: list[tuple[str, str | None, bytes]] = []
    while rest:
        if rest.startswith(b"--"):
            break
        if not rest.startswith(b"\r\n") or b"\r\n\r\n" not in rest:
            raise RejectedUpload("expected multipart form")
        rest = rest[2:]
        head, rest = rest.split(b"\r\n\r\n", 1)
        closing = b"\r\n" + delimiter
        index = rest.find(closing)
        if index < 0:
            raise RejectedUpload("expected multipart form")
        data = rest[:index]
        rest = rest[index + len(closing) :]
        disposition = ""
        for line in head.decode("utf-8", "replace").split("\r\n"):
            if line.lower().startswith("content-disposition:"):
                disposition = line.split(":", 1)[1]
        name = _param(disposition, "name")
        if name is None:
            continue
        parsed.append((name, _param(disposition, "filename"), data))
    return parsed


def _param(header: str, key: str) -> str | None:
    token = key + "="
    for piece in header.split(";"):
        item = piece.strip()
        if item.startswith(token):
            return item[len(token) :].strip().strip('"')
    return None


def _field(parts: list[tuple[str, str | None, bytes]], name: str) -> str:
    for key, _filename, data in parts:
        if key == name:
            return data.decode("utf-8")
    raise KeyError(name)


def _files(parts: list[tuple[str, str | None, bytes]], name: str) -> list[tuple[str, bytes]]:
    found = [(filename, data) for key, filename, data in parts if key == name and filename]
    if not found:
        raise KeyError(name)
    return found
