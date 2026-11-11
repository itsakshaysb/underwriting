import threading
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode

from underwriting.app import serve
from underwriting.store import CaseStore
from tests.samples import build_pdf


def _start(tmp_path: Path):
    store = CaseStore(tmp_path)
    server = serve(store, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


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
    return location.removeprefix("/cases/")


def _upload(server, case_id: str, data: bytes):
    boundary = "----sprint3"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="document_type"\r\n\r\n'
        f"RFQ\r\n"
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="submission.pdf"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    status, _location, _page = _request(
        server,
        "POST",
        f"/cases/{case_id}/documents",
        body,
        {"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    assert status == 303


def test_tariff_page_explains_a_missing_analysis_and_rates_structured_risk(tmp_path: Path):
    server = _start(tmp_path)
    case_id = _create(server, "EAR")
    status, location, _page = _request(server, "POST", f"/cases/{case_id}/tariff")
    assert status == 303
    status, _location, page = _request(server, "GET", location)
    assert 'id="tariff-status">MISSING_INPUT</span>' in page
    assert "no Structured Risk" in page
    _upload(
        server,
        case_id,
        build_pdf(
            [
                "\n".join(
                    [
                        "Sum insured: INR 10000000",
                        "Earthquake zone: Zone I",
                        "Nature of occupancy: Industrial",
                        "Project duration: 12 months",
                        "Contract value: INR 10000000",
                    ]
                )
            ]
        ),
    )
    status, location, _page = _request(server, "POST", f"/cases/{case_id}/analysis")
    assert status == 303
    status, location, _page = _request(server, "POST", f"/cases/{case_id}/tariff")
    assert status == 303
    status, _location, page = _request(server, "GET", location)
    assert 'id="tariff-status">PARTIAL</span>' in page
    assert 'id="tariff-completeness">This evaluation is not a complete premium.</p>' in page
    assert 'id="rule-ear_earthquake_additional_premium"' in page
    assert "per_mille_per_annum" in page
    # 10,000,000 × 0.5 / 1000.
    assert "5000.0" in page
    assert "master-files/EAR CAR Addons EQ Rate.xlsx" in page
    assert "page null" in page
    assert "car_storage_excess" not in page
    server.shutdown()


def test_new_document_clears_the_tariff_result(tmp_path: Path):
    server = _start(tmp_path)
    case_id = _create(server, "CAR")
    _upload(server, case_id, build_pdf(["Sum insured: INR 1000\nProject duration: 12 months\n"]))
    _request(server, "POST", f"/cases/{case_id}/analysis")
    _request(server, "POST", f"/cases/{case_id}/tariff")
    _status, _location, page = _request(server, "GET", f"/cases/{case_id}")
    assert 'id="tariff-status">' in page
    _upload(server, case_id, build_pdf(["Sum insured: INR 2000\n"]))
    _status, _location, cleared = _request(server, "GET", f"/cases/{case_id}")
    assert 'id="tariff-state">Tariff evaluation has not been run.</p>' in cleared
    server.shutdown()
