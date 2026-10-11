import zlib
from io import BytesIO

from docx import Document
from openpyxl import Workbook
from pypdf import PdfWriter


def build_pdf(page_texts: list[str]) -> bytes:
    streams = []
    for text in page_texts:
        if not text:
            streams.append(b"")
            continue
        parts = ["BT /F1 12 Tf 72 700 Td"]
        for index, line in enumerate(text.split("\n")):
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            if index:
                parts.append("0 -18 Td")
            parts.append(f"({escaped}) Tj")
        parts.append("ET")
        streams.append(" ".join(parts).encode())
    blobs = {}
    font_id = 3
    next_id = 4
    content_ids = []
    for _stream in streams:
        content_ids.append(next_id)
        next_id += 1
    page_ids = []
    for _stream in streams:
        page_ids.append(next_id)
        next_id += 1
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    blobs[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    blobs[2] = f"<< /Type /Pages /Count {len(streams)} /Kids [{kids}] >>".encode()
    blobs[font_id] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    for content_id, stream in zip(content_ids, streams):
        compressed = zlib.compress(stream)
        blobs[content_id] = (
            f"<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode()
            + compressed
            + b"\nendstream"
        )
    for page_id, content_id in zip(page_ids, content_ids):
        blobs[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
        ).encode()
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for index in range(1, next_id):
        offsets[index] = len(out)
        out += f"{index} 0 obj\n".encode() + blobs[index] + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {next_id}\n".encode()
    out += b"0000000000 65535 f \n"
    for index in range(1, next_id):
        out += f"{offsets[index]:010d} 00000 n \n".encode()
    out += f"trailer << /Size {next_id} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.encrypt("secret")
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def workbook_bytes(fill) -> bytes:
    workbook = Workbook()
    fill(workbook)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def document_bytes(fill) -> bytes:
    document = Document()
    fill(document)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()
