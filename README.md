# Underwriting

Local workbench for Contractor’s All Risks (CAR) and Erection All Risks (EAR) submissions.

The purpose is an evidence-backed underwriting workflow. Sprint 1 is the foundation: open a case, choose CAR or EAR, and keep the submission documents with that case. It does not price a risk or make an underwriting decision.

## Architecture

```text
Documents
    ↓
Case (this foundation)
    ↓
Document intelligence (separate module, already started)
    ↓
Structured risk
    ↓
CAR / EAR classification, exposure, tariff, add-ons, agents (not built)
```

A case holds `case_id`, `policy_type`, `status`, `created_at`, `updated_at`, and its documents. Each document holds `document_id`, `filename`, `document_type`, `file_reference`, `uploaded_at`, and `status`. CAR and EAR are separate policy types. Another product can be added on `PolicyType` later without replacing the case flow.

The case lives in process memory. Files are written under `data/`. Stopping the process drops the case list. Those files are not loaded again on the next start.

Tariff wording stays in the supplied documents under `master-files/`. Their contents are not rewritten here, and the application does not invent rates, excesses, limits, discounts, or loadings.

## Install

```bash
python3 -m pip install -e ".[dev]"
```

Python 3.11 or newer is required. Pytest is the test runner. The document-reading libraries are pypdf, openpyxl, and python-docx. No API key is required.

## Run

```bash
python3 -m underwriting
```

Open http://127.0.0.1:8765.

1. Create a case and select CAR or EAR.
2. Upload a PDF, DOC, DOCX, or XLSX and choose a document type.
3. Open the case. It shows the case id, policy, status, created time, updated time, and each document.

## Tests

```bash
python3 -m pytest -q
```

## Sprint 1 scope

Sprint 1 includes:

- project structure and this README
- case creation with a unique case id
- manual CAR or EAR selection
- upload of one or more documents and a manually chosen document type
- case and document details for the life of the process
- tests for creation, policy selection, document association, and case ids

Sprint 1 does not include retrieval indexes, embeddings, tariff calculation, add-on recommendations, machine-learning classification, language-model agents, or an underwriting decision.

Document reading was added only after a later request. Choose Analyze documents on a case to parse supported PDF, XLSX, and DOCX files into structured fields with evidence. Legacy DOC files are stored and reported as unsupported for parsing. That step does not call a language model and does not calculate a premium.

## Future components

These are not built:

- automatic CAR/EAR classification
- exposure analysis
- tariff engine
- add-on engine
- risk and referral assessment
- selective underwriting agents
- underwriting chair and final recommendation

## Tariff source files

- `master-files/CAR.DOC` is the CAR tariff, a legacy Word document.
- `master-files/EAR.DOC` is the EAR tariff, titled All India Tariff, a legacy Word document.
- `master-files/EAR CAR Addons EQ Rate.xlsx` is the add-on and earthquake rate workbook.

These files can be stored on a case. They are not parsed into rates.
