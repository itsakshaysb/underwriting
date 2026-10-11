# Underwriting

Local workbench for Contractor's All Risks and Erection All Risks cases.

Sprint 1 stores a case and its documents for the life of the process. It does not read document text or price a risk.

## Run

```bash
python -m underwriting
```

Open http://127.0.0.1:8765. Create a case as CAR or EAR, upload a PDF, XLSX, or DOCX, and choose a document type. The case stays available until you stop the process.

## Tests

```bash
python -m pytest -q
```
