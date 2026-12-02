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
from underwriting.ui import badge, indian_amount, local_nav, page, short_name
from underwriting.models import CASE_DETAILS, USER_POLICY_TYPES, DecisionOutcome, DocumentType, PolicyType
from underwriting.store import CaseNotFound, CaseStore, FileTooLarge, RejectedUpload, accepted_filename


MAX_FILES_PER_REQUEST = 10
_FORM_OVERHEAD = 256 * 1024
SECURITY_HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "same-origin"),
    (
        "Content-Security-Policy",
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "script-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    ),
)


def request_limit(store: CaseStore) -> int:
    """The largest request body accepted: a full upload of the most files allowed, and room for the form."""
    return store.max_upload_bytes * MAX_FILES_PER_REQUEST + _FORM_OVERHEAD


def cross_site(headers, host: str | None) -> bool:
    """True when a browser says the request came from another site, or another port on this machine.

    A browser that sends Sec-Fetch-Site is believed: "same-origin" is this application's own form, and "none" is
    a request the person made directly. Without it, the Origin header must name this host. Some browsers send
    "Origin: null" for their own form under a strict referrer policy, so Sec-Fetch-Site is checked first.
    """
    fetch_site = (headers.get("Sec-Fetch-Site") or "").strip().lower()
    if fetch_site in ("same-origin", "none"):
        return False
    if fetch_site in ("cross-site", "same-site"):
        return True
    origin = (headers.get("Origin") or "").strip()
    if not origin:
        return False
    if origin == "null" or not host:
        return True
    parsed = urlparse(origin)
    return parsed.netloc.lower() != host.strip().lower()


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
            if cross_site(self.headers, self.headers.get("Host")):
                self.close_connection = True
                self._send(403, "requests from another site are refused")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self.close_connection = True
                self._send(400, "the request length is not a number")
                return
            if length < 0:
                self.close_connection = True
                self._send(400, "the request length is not a number")
                return
            if length > request_limit(store):
                self.close_connection = True
                self._send(413, "the request is larger than the upload limit allows")
                return
            body = self.rfile.read(length)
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
                    if len(files) > MAX_FILES_PER_REQUEST:
                        raise RejectedUpload(f"at most {MAX_FILES_PER_REQUEST} files can be uploaded at once")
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
                except RejectedUpload as error:
                    message = str(error)
                    if "at most" not in message:
                        message = "file must be a PDF, DOC, DOCX, or XLSX with a document type"
                    self._send(400, message)
                    return
                except (ValueError, KeyError):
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
            if case_id is not None and path == f"/cases/{case_id}/details":
                fields = parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True)
                try:
                    store.set_details(case_id, {name: values[0] for name, values in fields.items()})
                except CaseNotFound:
                    self._send(404, "case not found")
                    return
                except RejectedUpload as error:
                    self._send(400, str(error))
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

        def end_headers(self) -> None:
            for name, value in SECURITY_HEADERS:
                self.send_header(name, value)
            super().end_headers()

        def _redirect(self, location: str) -> None:
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _existing_case(self, path: str) -> str | None:
            case_id = _case_id(path)
            if case_id is None:
                return None
            try:
                store.get_case(case_id)
            except CaseNotFound:
                return None
            return case_id

        def _send_json(self, body: dict) -> None:
            payload = json.dumps(body, indent=2, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _send(self, status: int, text: str) -> None:
            if not text.startswith("<!") and not urlparse(self.path).path.endswith(".json"):
                text = error_page(status, text, self._existing_case(urlparse(self.path).path))
            payload = text.encode("utf-8")
            self.send_response(status)
            kind = "text/html; charset=utf-8" if text.startswith("<!") else "text/plain; charset=utf-8"
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return Handler


_ERROR_HEADINGS = {
    400: "That was not accepted",
    403: "Refused",
    404: "Not found",
    413: "Too large",
}


def error_page(status: int, message: str, case_id: str | None) -> str:
    """An error as a page, with the reason and a way back, rather than bare text."""
    back = (
        f'<a class="back" href="/cases/{html.escape(case_id)}">Back to the case</a>'
        if case_id
        else '<a class="back" href="/">Back to the cases</a>'
    )
    return page(
        _ERROR_HEADINGS.get(status, "Something went wrong"),
        f"""<p class="eyebrow">Error {status}</p>
<h1>{_ERROR_HEADINGS.get(status, "Something went wrong")}</h1>
<section class="panel">
<p id="error-message">{html.escape(message)}</p>
<p>{back}</p>
</section>""",
    )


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
        f"<td>{badge(case.status.value)}</td>"
        f"<td>{html.escape(case.details.get('project_name', ''))}</td>"
        f"<td>{html.escape(short_name(case.headline.get('insured', '')))}</td>"
        f"<td>{html.escape(short_name(case.headline.get('principal', '')))}</td>"
        f"<td>{badge(case.headline['summary_status']) if case.headline.get('summary_status') else ''}</td>"
        f'<td class="number">{html.escape(indian_amount(case.headline.get("premium_total", "")))}</td>'
        f"<td>{html.escape(case.decision.outcome.value if case.decision else '')}</td>"
        f"<td>{html.escape(case.details.get('assigned_reviewer', ''))}</td>"
        f"<td>{len(case.documents)}</td>"
        f'<td><span class="date">{case.updated_at.strftime("%Y-%m-%d")}</span> {case.updated_at.strftime("%H:%M")}</td>'
        "</tr>"
        for case in reversed(cases)
    )
    table = (
        '<table id="cases"><tr><th>Case</th><th>Policy</th><th>Status</th><th>Project</th><th>Insured</th><th>Principal</th><th>Summary</th>'
        f"<th>Indicative total</th><th>Decision</th><th>Reviewer</th><th>Files</th><th>Updated</th></tr>{rows}</table>"
        if cases
        else '<p id="cases">No cases yet.</p>'
    )
    return page(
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
        current="cases",
        wide=True,
    )




def details_form(case) -> str:
    fields = "".join(
        f'<label>{html.escape(label)} <input name="{name}" value="{html.escape(case.details.get(name, ""))}" '
        f'size="{min(longest, 40)}"></label>'
        for name, label, longest in CASE_DETAILS
    )
    return f"""<form id="case-details" method="post" action="/cases/{html.escape(case.case_id)}/details">
{fields}
<button type="submit">Save case details</button>
</form>"""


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
<p>Status {badge(proposals.status, "proposals-status")}.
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
    name = (
        case.details.get("project_name")
        or short_name(case.headline.get("principal", ""))
        or short_name(case.headline.get("insured", ""))
        or f"{case.policy_type.value} case"
    )
    sections = [
        ("sec-overview", "Overview"),
        ("sec-details", "Details"),
        ("sec-documents", "Documents"),
        ("sec-analysis", "Analysis"),
        ("sec-proposals", "From prose"),
        ("sec-inputs", "Inputs"),
        ("sec-summary", "Summary"),
        ("sec-council", "Council"),
        ("sec-decision", "Decision"),
        ("sec-tariff", "Tariff"),
        ("sec-history", "History"),
    ]
    summary_status = case.headline.get("summary_status")
    return page(
        f"{name} · {case.policy_type.value} case",
        f"""<header class="case-hero" id="sec-overview">
<p class="eyebrow">{badge(case.policy_type.value, "policy-type")} Case <span id="case-id">{html.escape(case.case_id)}</span></p>
<h1>{html.escape(name)}</h1>
<div class="facts">
<p><span class="label">Status</span>{badge(case.status.value, "case-status")}</p>
<p><span class="label">Summary</span>{badge(summary_status) if summary_status else '<span class="muted">not run</span>'}</p>
<p><span class="label">Indicative total</span>{html.escape(indian_amount(case.headline.get("premium_total") or "not given"))}</p>
<p><span class="label">Insured</span>{html.escape(short_name(case.headline.get("insured", "")) or "not read")}</p>
<p><span class="label">Reviewer</span>{html.escape(case.details.get("assigned_reviewer") or "not assigned")}</p>
<p><span class="label">Created</span><span id="created-at">{_timestamp(case.created_at)}</span></p>
<p><span class="label">Updated</span><span id="updated-at">{_timestamp(case.updated_at)}</span></p>
</div>
</header>
<section class="panel" id="sec-details">
<h2>Case details</h2>
{details_form(case)}
</section>
<section class="panel" id="sec-documents">
<h2>Documents</h2>
<ul id="documents">{documents}</ul>
<form class="upload" method="post" action="/cases/{html.escape(case.case_id)}/documents" enctype="multipart/form-data">
<label>Document type <select name="document_type">{types}</select></label>
<label>Files <input type="file" name="file" multiple required></label>
<button type="submit">Upload document</button>
</form>
</section>
<section class="panel" id="sec-analysis">
<h2>Document analysis</h2>
<form method="post" action="/cases/{html.escape(case.case_id)}/analysis">
<button type="submit">Analyze documents</button>
</form>
{analysis_html(analysis) if analysis is not None else '<p id="analysis-state">Analysis has not been run.</p>'}
</section>
<section class="panel" id="sec-proposals">
<h2>Values proposed from prose</h2>
{proposals_html(case, proposals, prose_enabled)}
</section>
<section class="panel" id="sec-inputs">
<h2>Underwriter inputs</h2>
{manual_form(case, analysis, manual or {}, manual_errors or {})}
</section>
<section class="panel" id="sec-summary">
<h2>Underwriting summary</h2>
<form method="post" action="/cases/{html.escape(case.case_id)}/underwriting">
<button type="submit">Run underwriting</button>
</form>
{summary_html(summary)}
</section>
<section class="panel" id="sec-council">
<h2>Language-model council</h2>
{council_html(case, council, council_available, summary)}
</section>
<section class="panel" id="sec-decision">
{decision_html(case, summary)}
</section>
<section class="panel" id="sec-tariff">
<h2>Tariff evaluation</h2>
<form method="post" action="/cases/{html.escape(case.case_id)}/tariff">
<button type="submit">Run tariff evaluation</button>
</form>
{tariff_html(tariff)}
</section>
<section class="panel" id="sec-history">
<h2>History</h2>
{history_html(case)}
</section>""",
        subnav=local_nav(name, sections),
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
<p>Status {badge(report.status, extra="council-status")}.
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
<p>Status {badge(chair.status, "chair-status")}. {html.escape(chair.note)}</p>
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
    return f"""<p>Council {badge(council.status, "council-status")}.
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
<p>Decision {badge(decision.outcome.value, "decision-outcome")} by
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
        '<section class="panel"><h2>Language-model council</h2>' + council_findings_html(council) + "</section>"
        if council is not None and council.status != "DISABLED"
        else ""
    )
    title = case.details.get("project_name") or short_name(case.headline.get("principal", "")) or case.case_id
    return page(
        f"Underwriting report · {title}",
        f"""<div id="report">
<p class="eyebrow">{html.escape(title)} · {case.policy_type.value}</p>
<h1>Underwriting report</h1>
<p class="no-print lede"><a href="/cases/{html.escape(case.case_id)}">Back to the case</a>. Use the browser's Print to save as PDF.</p>
<section class="panel">
<table>
<tr><th>Case</th><td>{html.escape(case.case_id)}</td></tr>
<tr><th>Policy type</th><td>{case.policy_type.value}</td></tr>
<tr><th>Project</th><td>{html.escape(case.details.get("project_name", ""))}</td></tr>
<tr><th>Broker</th><td>{html.escape(case.details.get("broker", ""))}</td></tr>
<tr><th>Received on</th><td>{html.escape(case.details.get("received_on", ""))}</td></tr>
<tr><th>Assigned reviewer</th><td>{html.escape(case.details.get("assigned_reviewer", ""))}</td></tr>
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
