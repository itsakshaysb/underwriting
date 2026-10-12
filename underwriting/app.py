import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from underwriting.document_intelligence.report import analysis_html
from underwriting.tariff_engine.report import tariff_html
from underwriting.models import USER_POLICY_TYPES, DocumentType, PolicyType
from underwriting.store import CaseNotFound, CaseStore, FileTooLarge, RejectedUpload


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
                self._send(200, case_page(case, store.get_analysis(case_id), store.get_tariff(case_id)))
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
                    filename, data = _file(parts, "file")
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
    rows = "\n".join(
        f'<li><a href="/cases/{html.escape(case.case_id)}">{html.escape(case.case_id)}</a> {case.policy_type.value}</li>'
        for case in store.list_cases()
    )
    return f"""<!DOCTYPE html>
<html>
<head><title>Underwriting cases</title></head>
<body>
<h1>Create case</h1>
<form method="post" action="/cases">
{options}
<button type="submit">Create case</button>
</form>
<h2>Open a case</h2>
<ul id="cases">{rows}</ul>
</body>
</html>
"""


def case_page(case, analysis=None, tariff=None) -> str:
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
    return f"""<!DOCTYPE html>
<html>
<head><title>Case {html.escape(case.case_id)}</title></head>
<body>
<p>Case <span id="case-id">{html.escape(case.case_id)}</span></p>
<p>Policy <span id="policy-type">{case.policy_type.value}</span></p>
<p>Status <span id="case-status">{case.status.value}</span></p>
<p>Created <span id="created-at">{_timestamp(case.created_at)}</span></p>
<p>Updated <span id="updated-at">{_timestamp(case.updated_at)}</span></p>
<h2>Documents</h2>
<ul id="documents">{documents}</ul>
<form method="post" action="/cases/{html.escape(case.case_id)}/documents" enctype="multipart/form-data">
<label>Document type <select name="document_type">{types}</select></label>
<label>File <input type="file" name="file" required></label>
<button type="submit">Upload document</button>
</form>
<h2>Document analysis</h2>
<form method="post" action="/cases/{html.escape(case.case_id)}/analysis">
<button type="submit">Analyze documents</button>
</form>
{analysis_html(analysis) if analysis is not None else '<p id="analysis-state">Analysis has not been run.</p>'}
<h2>Tariff evaluation</h2>
<form method="post" action="/cases/{html.escape(case.case_id)}/tariff">
<button type="submit">Run tariff evaluation</button>
</form>
{tariff_html(tariff)}
<p><a href="/">All cases</a></p>
</body>
</html>
"""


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


def _file(parts: list[tuple[str, str | None, bytes]], name: str) -> tuple[str, bytes]:
    for key, filename, data in parts:
        if key == name and filename:
            return filename, data
    raise KeyError(name)
