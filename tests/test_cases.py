import threading
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode

from underwriting.app import serve
from underwriting.store import CaseStore, accepted_filename

PDF = b"%PDF-1.4 synthetic"
XLSX = b"PK\x03\x04 synthetic-xlsx"
DOCX = b"PK\x03\x04 synthetic-docx"


def _start(tmp_path: Path):
    store = CaseStore(tmp_path)
    server = serve(store, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, store


def _request(server, method: str, path: str, body: bytes = b"", headers=None):
    connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    connection.request(method, path, body=body, headers=headers or {})
    response = connection.getresponse()
    payload = response.read()
    location = response.getheader("Location")
    status = response.status
    connection.close()
    return status, location, payload.decode("utf-8")


def _create(server, policy: str) -> str:
    status, location, _body = _request(
        server,
        "POST",
        "/cases",
        urlencode({"policy_type": policy}).encode(),
        {"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status == 303
    assert location is not None
    return location.removeprefix("/cases/")


def _upload(server, case_id: str, filename: str, document_type: str, data: bytes):
    boundary = "----sprint1"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="document_type"\r\n\r\n'
        f"{document_type}\r\n"
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    return _request(
        server,
        "POST",
        f"/cases/{case_id}/documents",
        body,
        {"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )


def test_create_car_case(tmp_path: Path):
    server, _store = _start(tmp_path)
    case_id = _create(server, "CAR")
    status, _location, page = _request(server, "GET", f"/cases/{case_id}")
    assert status == 200
    assert f'id="case-id">{case_id}</span>' in page
    assert 'id="policy-type">CAR</span>' in page
    assert 'id="case-status">DRAFT</span>' in page
    server.shutdown()


def test_create_ear_case(tmp_path: Path):
    server, _store = _start(tmp_path)
    case_id = _create(server, "EAR")
    _status, _location, page = _request(server, "GET", f"/cases/{case_id}")
    assert 'id="policy-type">EAR</span>' in page
    server.shutdown()


def test_case_ids_are_unique(tmp_path: Path):
    server, _store = _start(tmp_path)
    first = _create(server, "CAR")
    second = _create(server, "EAR")
    assert first != second
    assert len(first) == 32
    assert len(second) == 32
    server.shutdown()


def test_upload_associates_one_document(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "CAR")
    status, location, _body = _upload(server, case_id, "slip.pdf", "RFQ", PDF)
    assert status == 303
    assert location == f"/cases/{case_id}"
    _status, _location, page = _request(server, "GET", f"/cases/{case_id}")
    assert "slip.pdf" in page
    assert "RFQ" in page
    case = store.get_case(case_id)
    assert case.documents[0].filename == "slip.pdf"
    assert case.documents[0].document_type.value == "RFQ"
    assert case.documents[0].status.value == "UPLOADED"
    assert (tmp_path / case.documents[0].file_reference).read_bytes() == PDF
    server.shutdown()


def test_case_keeps_multiple_documents(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "EAR")
    _upload(server, case_id, "boq.xlsx", "BOQ", XLSX)
    _upload(server, case_id, "contract.docx", "CONTRACT", DOCX)
    _status, _location, page = _request(server, "GET", f"/cases/{case_id}")
    assert "boq.xlsx" in page
    assert "BOQ" in page
    assert "contract.docx" in page
    assert "CONTRACT" in page
    case = store.get_case(case_id)
    assert [item.filename for item in case.documents] == ["boq.xlsx", "contract.docx"]
    server.shutdown()


def test_retrieve_case_after_save(tmp_path: Path):
    server, _store = _start(tmp_path)
    case_id = _create(server, "CAR")
    _upload(server, case_id, "inspect.pdf", "RISK_INSPECTION", PDF)
    first_status, _location, first = _request(server, "GET", f"/cases/{case_id}")
    second_status, _location, second = _request(server, "GET", f"/cases/{case_id}")
    assert first_status == 200
    assert second_status == 200
    assert first == second
    assert "inspect.pdf" in second
    server.shutdown()


def test_unknown_policy_is_rejected(tmp_path: Path):
    server, store = _start(tmp_path)
    status, _location, body = _request(
        server,
        "POST",
        "/cases",
        urlencode({"policy_type": "UNKNOWN"}).encode(),
        {"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status == 400
    assert body == "policy type must be CAR or EAR"
    assert store.list_cases() == []
    server.shutdown()


def test_text_file_is_rejected(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "CAR")
    status, _location, body = _upload(server, case_id, "notes.txt", "OTHER", b"hello")
    assert status == 400
    assert "PDF, DOC, DOCX, or XLSX" in body
    assert store.get_case(case_id).documents == []
    server.shutdown()


def test_master_tariff_files_pass_the_upload_gate():
    root = Path("master-files")
    car = (root / "CAR.DOC").read_bytes()
    ear = (root / "EAR.DOC").read_bytes()
    rates = (root / "EAR CAR Addons EQ Rate.xlsx").read_bytes()
    assert accepted_filename("CAR.DOC", car) == "CAR.DOC"
    assert accepted_filename("EAR.DOC", ear) == "EAR.DOC"
    assert accepted_filename("EAR CAR Addons EQ Rate.xlsx", rates) == "EAR CAR Addons EQ Rate.xlsx"


def test_home_lists_saved_case(tmp_path: Path):
    server, _store = _start(tmp_path)
    case_id = _create(server, "CAR")
    status, _location, page = _request(server, "GET", "/")
    assert status == 200
    assert f'href="/cases/{case_id}">{case_id}</a> CAR' in page
    server.shutdown()
