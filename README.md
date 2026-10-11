# Underwriting

Local workbench for Contractor's All Risks and Erection All Risks cases.

Sprint 1 stores a case and its documents for the life of the process. Sprint 2 reads supported uploads into a structured risk record with evidence. It does not price a risk, score a submission, or call a model.

## Setup

```bash
python3 -m pip install -e ".[dev]"
```

Runtime libraries are pypdf, openpyxl, and python-docx. No API key is required. `UNDERWRITING_LLM_API_KEY` is ignored. This sprint does not send documents to a language model.

## Run

```bash
python3 -m underwriting
```

Open http://127.0.0.1:8765.

1. Create a case as CAR or EAR.
2. Upload a PDF, DOC, DOCX, or XLSX and choose a document type.
3. Open the case and choose Analyze documents.

The case, the files, and the analysis stay available until you stop the process. They are not reloaded from `data/` on the next start.

## What analysis shows

- A parsing summary for each document, including PDF page numbers and pages where no text was found.
- Sheet names and cell references for XLSX, and paragraph or table references for DOCX.
- A structured risk record. Each field is extracted, not provided, conflicting, or needing review.
- The evidence behind a value. Conflicting amounts stay side by side. The screen does not pick one.
- The manually chosen document type. If the text looks like a different type, the difference is flagged and the manual type stays.

Dates written as `01/04/2026` are read as day, month, year. `2026-04-01` is also accepted. A percentage such as `10%` is stored as 10 percent, not as 0.10. Contract value and sum insured are separate fields.

## Supported formats and limits

| Upload | Analysis |
| --- | --- |
| PDF | Text on each page. Encrypted PDFs fail. Pages with no text are marked missing. OCR is not used. |
| XLSX | Sheet names, cell values, and label/value tables. Formulas are kept as formulas and are not calculated. Macros are not executed. |
| DOCX | Paragraphs, headings, and tables. Page numbers are not invented. |
| DOC | Stored only. Legacy Word files are reported as unsupported for parsing. |

Uploads are limited to 20 MB. Workbooks and documents also have page, sheet, cell, and uncompressed-size limits. A file that fails to parse is reported on the case. Other documents on that case are still analyzed.

Heuristic confidence is a rank from the label match. It is not a probability.

## Tests

```bash
python3 -m pytest -q
```

## Tariff source files

The authoritative tariff documents live in `master-files/`.

- `CAR.DOC` is the CAR tariff. It is a legacy Word document, 61 pages.
- `EAR.DOC` is the EAR tariff, titled All India Tariff. It is a legacy Word document, 98 pages.
- `EAR CAR Addons EQ Rate.xlsx` is the add-on and earthquake rate workbook.

These files can be stored on a case. Sprint 2 does not parse the legacy DOC tariffs and does not calculate a premium from the workbook.

## Not in this sprint

Tariff and premium calculation, add-on selection, exposure scoring, machine-learning classifiers, retrieval indexes, and underwriting recommendations are later work.
