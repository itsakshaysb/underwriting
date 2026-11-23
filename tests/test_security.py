"""The web application refuses cross-site posts and oversized requests, and sends protective headers."""

import http.client
import threading
from pathlib import Path

from underwriting.app import MAX_FILES_PER_REQUEST, SECURITY_HEADERS, request_limit, serve
from underwriting.models import PolicyType
from underwriting.store import CaseStore


def _server(tmp_path: Path, max_upload_bytes: int = 20 * 1024 * 1024):
    store = CaseStore(tmp_path, max_upload_bytes=max_upload_bytes)
    server = serve(store, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return store, server, server.server_address[1]


def _call(port: int, method: str, path: str, body: bytes = b"", headers: dict | None = None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request(method, path, body=body, headers=headers or {})
    response = connection.getresponse()
    data = response.read().decode("utf-8")
    result = response.status, dict(response.getheaders()), data
    connection.close()
    return result


def test_every_response_carries_the_protective_headers(tmp_path: Path):
    _store, server, port = _server(tmp_path)
    for status, headers, _body in (_call(port, "GET", "/"), _call(port, "GET", "/missing")):
        assert status in (200, 404)
        for name, value in SECURITY_HEADERS:
            assert headers[name] == value
    assert "script-src 'none'" in dict(SECURITY_HEADERS)["Content-Security-Policy"]
    server.shutdown()


def test_a_post_from_another_site_is_refused_and_changes_nothing(tmp_path: Path):
    store, server, port = _server(tmp_path)
    form = {"Content-Type": "application/x-www-form-urlencoded"}
    status, _headers, text = _call(port, "POST", "/cases", b"policy_type=CAR", {**form, "Origin": "https://attacker.example"})
    assert status == 403 and "another site" in text
    status, _headers, _text = _call(port, "POST", "/cases", b"policy_type=CAR", {**form, "Sec-Fetch-Site": "cross-site"})
    assert status == 403
    status, _headers, _text = _call(port, "POST", "/cases", b"policy_type=CAR", {**form, "Origin": "null"})
    assert status == 403
    # Another port on this machine is another site.
    status, _headers, _text = _call(port, "POST", "/cases", b"policy_type=CAR", {**form, "Sec-Fetch-Site": "same-site"})
    assert status == 403
    assert store.list_cases() == []
    # A browser posting the application's own form may send Origin: null with Sec-Fetch-Site: same-origin.
    status, _headers, _text = _call(
        port, "POST", "/cases", b"policy_type=CAR", {**form, "Origin": "null", "Sec-Fetch-Site": "same-origin"}
    )
    assert status == 303
    store_cases = store.list_cases()
    assert len(store_cases) == 1
    # The application's own page sends its own origin.
    status, _headers, _text = _call(port, "POST", "/cases", b"policy_type=CAR", {**form, "Origin": f"http://127.0.0.1:{port}"})
    assert status == 303
    # A client that sends no origin, such as a script on this machine, is not a browser on another site.
    status, _headers, _text = _call(port, "POST", "/cases", b"policy_type=EAR", form)
    assert status == 303
    assert [case.policy_type for case in store.list_cases()] == [PolicyType.CAR, PolicyType.CAR, PolicyType.EAR]
    server.shutdown()


def test_an_oversized_or_malformed_request_is_refused_before_it_is_read(tmp_path: Path):
    store, server, port = _server(tmp_path, max_upload_bytes=1024)
    limit = request_limit(store)
    assert limit == 1024 * MAX_FILES_PER_REQUEST + 256 * 1024
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.putrequest("POST", "/cases")
    connection.putheader("Content-Length", str(limit + 1))
    connection.putheader("Content-Type", "application/x-www-form-urlencoded")
    connection.endheaders()
    response = connection.getresponse()
    assert response.status == 413
    connection.close()
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.putrequest("POST", "/cases")
    connection.putheader("Content-Length", "lots")
    connection.endheaders()
    response = connection.getresponse()
    assert response.status == 400
    connection.close()
    assert store.list_cases() == []
    server.shutdown()


def test_too_many_files_in_one_upload_are_refused(tmp_path: Path):
    from samples import build_pdf

    store, server, port = _server(tmp_path)
    case = store.create_case(PolicyType.CAR)
    boundary = "----many"
    pdf = build_pdf(["Note"])
    body = f'--{boundary}\r\nContent-Disposition: form-data; name="document_type"\r\n\r\nOTHER\r\n'.encode()
    for number in range(MAX_FILES_PER_REQUEST + 1):
        body += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="n{number}.pdf"\r\n'
            "Content-Type: application/pdf\r\n\r\n"
        ).encode() + pdf + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    status, _headers, text = _call(
        port, "POST", f"/cases/{case.case_id}/documents", body, {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    )
    assert status == 400
    assert f"at most {MAX_FILES_PER_REQUEST} files" in text
    assert store.get_case(case.case_id).documents == []
    server.shutdown()
