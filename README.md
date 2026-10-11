# Underwriting

Local workbench for Contractor's All Risks and Erection All Risks cases.

Sprint 1 stores a case and its documents for the life of the process. It does not read document text or price a risk.

## Run

```bash
python -m underwriting
```

Open http://127.0.0.1:8765. Create a case as CAR or EAR, upload a PDF, DOC, DOCX, or XLSX, and choose a document type. The case stays available until you stop the process.

## Tests

```bash
python -m pytest -q
```

## Tariff source files

The authoritative tariff documents live in `master-files/`.

- `CAR.DOC` is the CAR tariff. It is a legacy Word document, 61 pages.
- `EAR.DOC` is the EAR tariff, titled All India Tariff. It is a legacy Word document, 98 pages.
- `EAR CAR Addons EQ Rate.xlsx` is the add-on and earthquake rate workbook.

Sprint 1 can store these files on a case. It does not parse them yet.
