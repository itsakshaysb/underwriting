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
    created = page.split('id="created-at">', 1)[1].split("</span>", 1)[0]
    updated = page.split('id="updated-at">', 1)[1].split("</span>", 1)[0]
    assert created == updated
    assert created.endswith("+00:00")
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
    uploaded = case.documents[0].uploaded_at.isoformat(timespec="seconds")
    assert f'class="uploaded-at">{uploaded}</span>' in page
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
    assert '<p id="error-message">policy type must be CAR or EAR</p>' in body
    assert '<a class="back" href="/">Back to the cases</a>' in body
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
    assert f'<a href="/cases/{case_id}">{case_id[:8]}</a></td><td>CAR</td><td><span class="badge plain">DRAFT</span></td>' in page
    assert 'id="count-total">1</span>' in page
    assert 'id="count-car">1</span>' in page
    assert 'id="count-ear">0</span>' in page
    server.shutdown()


DOCUMENT_TYPES = (
    "RFQ",
    "PROPOSAL",
    "BOQ",
    "SCHEDULE",
    "RISK_INSPECTION",
    "ENGINEERING_REPORT",
    "CONTRACT",
    "EQUIPMENT_LIST",
    "OTHER",
)
DOC = b"\xd0\xcf\x11\xe0 synthetic-doc"


def test_document_is_associated_with_the_selected_case(tmp_path: Path):
    server, store = _start(tmp_path)
    car_id = _create(server, "CAR")
    ear_id = _create(server, "EAR")
    status, _location, _body = _upload(server, car_id, "slip.pdf", "RFQ", PDF)
    assert status == 303
    _status, _location, car_page = _request(server, "GET", f"/cases/{car_id}")
    _status, _location, ear_page = _request(server, "GET", f"/cases/{ear_id}")
    assert "slip.pdf" in car_page
    assert "RFQ" in car_page
    assert "slip.pdf" not in ear_page
    car = store.get_case(car_id)
    assert store.get_case(ear_id).documents == []
    assert len(car.documents) == 1
    assert car.documents[0].file_reference.startswith(f"{car_id}/")
    assert (tmp_path / car.documents[0].file_reference).read_bytes() == PDF
    server.shutdown()


def test_each_document_type_can_be_selected(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "CAR")
    for index, document_type in enumerate(DOCUMENT_TYPES):
        status, _location, _body = _upload(
            server, case_id, f"file-{index}.pdf", document_type, PDF
        )
        assert status == 303
    case = store.get_case(case_id)
    assert [item.document_type.value for item in case.documents] == list(DOCUMENT_TYPES)
    _status, _location, page = _request(server, "GET", f"/cases/{case_id}")
    for document_type in DOCUMENT_TYPES:
        assert document_type in page
    server.shutdown()


def test_document_ids_are_unique(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "EAR")
    _upload(server, case_id, "one.pdf", "PROPOSAL", PDF)
    _upload(server, case_id, "two.pdf", "SCHEDULE", PDF)
    documents = store.get_case(case_id).documents
    assert documents[0].document_id != documents[1].document_id
    assert documents[0].document_id != case_id
    assert len(documents[0].document_id) == 32
    server.shutdown()


def test_upload_keeps_file_bytes(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "CAR")
    payload = PDF + b"\r\n\r\n"
    status, _location, _body = _upload(server, case_id, "slip.pdf", "RFQ", payload)
    assert status == 303
    document = store.get_case(case_id).documents[0]
    assert (tmp_path / document.file_reference).read_bytes() == payload
    server.shutdown()


def test_invalid_files_are_rejected(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "CAR")
    rejected = (
        ("notes.txt", b"hello"),
        ("photo.png", b"\x89PNG\r\n"),
        ("empty.pdf", b""),
        ("fake.pdf", b"not a pdf"),
        ("fake.xlsx", PDF),
        ("fake.doc", PDF),
    )
    for filename, data in rejected:
        status, _location, body = _upload(server, case_id, filename, "OTHER", data)
        assert status == 400
        assert '<p id="error-message">file must be a PDF, DOC, DOCX, or XLSX with a document type</p>' in body
        assert f'<a class="back" href="/cases/{case_id}">Back to the case</a>' in body
    assert store.get_case(case_id).documents == []
    assert [path.name for path in tmp_path.rglob("*")] == ["cases.json"]
    server.shutdown()


def test_invalid_document_type_is_rejected(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "EAR")
    status, _location, body = _upload(server, case_id, "slip.pdf", "TARIFF", PDF)
    assert status == 400
    assert "document type" in body
    assert store.get_case(case_id).documents == []
    server.shutdown()


def test_legacy_doc_upload_is_stored(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "EAR")
    status, _location, _body = _upload(server, case_id, "tariff.doc", "OTHER", DOC)
    assert status == 303
    document = store.get_case(case_id).documents[0]
    assert document.filename == "tariff.doc"
    assert (tmp_path / document.file_reference).read_bytes() == DOC
    server.shutdown()


def test_upload_uses_the_file_base_name(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "CAR")
    status, _location, _body = _upload(server, case_id, "../../slip.pdf", "CONTRACT", PDF)
    assert status == 303
    document = store.get_case(case_id).documents[0]
    assert document.filename == "slip.pdf"
    assert ".." not in document.file_reference
    assert (tmp_path / document.file_reference).read_bytes() == PDF
    server.shutdown()


def test_case_status_follows_the_work_and_records_timestamps(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "CAR")
    created = store.get_case(case_id)
    assert created.status.value == "DRAFT"
    assert created.created_at == created.updated_at
    assert created.created_at.tzinfo is not None
    _upload(server, case_id, "slip.pdf", "ENGINEERING_REPORT", PDF)
    saved = store.get_case(case_id)
    assert saved.status.value == "RECEIVED"
    assert saved.updated_at >= created.created_at
    assert saved.documents[0].uploaded_at == saved.updated_at
    assert saved.documents[0].status.value == "UPLOADED"
    store.analyze(case_id)
    assert store.get_case(case_id).status.value == "READY_FOR_ANALYSIS"
    server.shutdown()


def test_cases_and_entered_values_survive_a_restart(tmp_path: Path):
    server, store = _start(tmp_path)
    case_id = _create(server, "CAR")
    _upload(server, case_id, "slip.pdf", "EQUIPMENT_LIST", PDF)
    assert store.set_manual(case_id, {"sum_insured": "50,000,000", "project_months": "18"}) == {}
    server.shutdown()
    fresh = CaseStore(tmp_path)
    reloaded = fresh.get_case(case_id)
    assert reloaded.policy_type.value == "CAR"
    assert reloaded.status.value == "RECEIVED"
    assert reloaded.created_at == store.get_case(case_id).created_at
    assert [document.filename for document in reloaded.documents] == ["slip.pdf"]
    assert reloaded.documents[0].document_type.value == "EQUIPMENT_LIST"
    assert (tmp_path / reloaded.documents[0].file_reference).read_bytes() == PDF
    assert fresh.get_manual(case_id) == {"sum_insured": "50000000", "project_months": "18"}
    assert fresh.get_analysis(case_id) is None
    assert fresh.get_tariff(case_id) is None