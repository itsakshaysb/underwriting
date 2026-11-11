# Underwriting

Local workbench for Contractor’s All Risks (CAR) and Erection All Risks (EAR) submissions.

The purpose is an evidence-backed underwriting workflow. Sprint 1 is the foundation: open a case, choose CAR or EAR, and keep the submission documents with that case. Sprint 2 reads supported documents into Structured Risk. Sprint 3 evaluates a deterministic CAR/EAR tariff against that Structured Risk. It does not accept or reject a risk.

## Architecture

```text
Documents
    ↓
Case
    ↓
Document intelligence
    ↓
Structured risk
    ↓
Policy-specific tariff rules (Sprint 3)
    ↓
Exposure, add-ons, agents (not built)
```

A case holds `case_id`, `policy_type`, `status`, `created_at`, `updated_at`, and its documents. Each document holds `document_id`, `filename`, `document_type`, `file_reference`, `uploaded_at`, and `status`. CAR and EAR are separate policy types. Another product can be added on `PolicyType` later without replacing the case flow.

The case lives in process memory. Files are written under `data/`. Stopping the process drops the case list. Those files are not loaded again on the next start.

Tariff wording stays in the supplied documents under `master-files/`. Their contents are not rewritten here. The tariff engine uses only provisions whose source text supports the calculation. It does not invent a basic rate, a page number, or a missing formula.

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
4. Choose Analyze documents, then Run tariff evaluation. The tariff section shows each rule, its inputs, formula, and source excerpt. If Structured Risk is missing or a rule is not verified, the page says why no definitive premium was produced.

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

Document reading was added only after a later request. Choose Analyze documents on a case to parse supported PDF, XLSX, and DOCX files into structured fields with evidence. Legacy DOC files are stored and reported as unsupported for parsing. That step does not call a language model.

## Sprint 3 tariff engine

Rules live in `underwriting/tariff_engine/rules/car.json` and `ear.json`. CAR rules are not applied to an EAR case. The loader rejects a rule that claims a page number, because the legacy Word files were read as text and original pagination was not established. Every result says `page: null` and keeps that limitation.

A full case evaluation is not `SUCCESS` unless every applicable rule succeeds. A verified earthquake premium together with an unsupported basic rate is `PARTIAL`. Missing inputs, contradictory units, and ineligible jurisdiction do not produce a premium.

Monetary and rate arithmetic uses `decimal.Decimal`. Per mille divides by 1000. Percent divides by 100. The tariff states no rounding method, so results are left exact. Contract value is never substituted for sum insured. The basic rate schedule is not read from the Word tables, because that grid did not convert reliably.

### Verified calculations

These rules calculate from the tariff text. A rupee premium is returned only where the formula and the base are both stated.

- CAR and EAR earthquake fire and shock, Zones I–IV, for a period of up to 12 months. The rate comes from the EQ Rate table in `master-files/EAR CAR Addons EQ Rate.xlsx` (sheet `Zone And STFI`), which the project owner chose over the rates in the tariff text. It depends on the zone and on whether the occupancy is industrial or non-industrial:

  | Zone | Industrial | Non-industrial |
  | --- | --- | --- |
  | I | 0.5 | 0.25 |
  | II | 0.25 | 0.15 |
  | III | 0.1 | 0.1 |
  | IV | 0.05 | 0.05 |

  The rate is per mille per annum on the sum insured. A shorter period is pro-rata by months over 12. Longer than 12 months is not calculated: the EAR tariff says the rate should be reworked and gives no formula, and the CAR tariff states pro-rata only for a period shorter than one year. Without an occupancy of industrial or non-industrial, no earthquake premium is produced. Each result carries a warning that the workbook rates replace the tariff text rates (Zone I 1.00, Zone II 0.50, Zones III and IV nil).
- CAR and EAR escalation chargeable base. The worked example is sum insured Rs 4 crore and 10% escalation, charged on Rs 20 lakh. The request is capped at 50% of sum insured, and the chargeable base is 50% of that amount. The rupee premium is withheld because it needs the prescribed basic rate. EAR accepts a percentage only.
- CAR storage excess of Rs 1,500 each claim. The CAR storage premium rate has no stated base, so that premium is not calculated.
- EAR storage excess: 10% of the claim amount, minimum Rs 5,000, during storage. A testing-period storage claim is not calculated. The EAR storage premium rate is per month and is not the CAR per-annum rate; its base is not stated.
- Higher-excess discount at the stated multiples only (2, 5, 10, 20, 30, 40, 50, 100, and above 100). CAR requires the normal and AOG/collapse multiples to match. EAR requires the normal and testing-period multiples to match. Other multiples are not interpolated. This scale is not applied above Rs 100 crore, where the annex states a different order.
- Large-project net rate above Rs 100 crore and up to Rs 1,500 crore. Order: supplied basic rate, then volume discount (10%, 15%, or 22½%), then voluntary-excess discount, then a floor of 30% of the basic rate. The basic rate is an input. It is not a lookup from the rate schedule. At or below Rs 100 crore the annex does not apply. The tariff’s own maximum discounts stay above the 30% floor.
- CAR and EAR air freight only: 5% of the indemnity selected, and excess of 5% of the air freight incurred. The additional policy excess is not a single amount, so it is not added.
- CAR and EAR additional customs duty: 2% of the amount selected, and excess of 5% of the duty incurred. EAR says the amount cannot be reinstated. The separate EAR sentence that marine duty is covered at the marine import rate has no number.
- Third-party liability limits. Up to Rs 10 crore sum insured, the tariff limit is Rs 1 crore. Above that, the limit is 10% of the completely erected value or Rs 10 crore, whichever is lower. The erected value is not taken from the sum insured. No third-party premium is calculated.
- CAR extension claims adjustment for sum insured above Rs 100 crore, including the statement that the final rate is not less than 40% of the basic CAR rate. The published band’s largest discount is 20%, so that floor does not bind for this band alone.
- CAR jurisdiction: India and civil works more than 50% of contract value. Exactly 50% is outside the tariff. EAR jurisdiction is India only. A city name is not treated as proof of India.
- CPM attachment threshold, separately for the CAR text and the EAR text: the lower of 5% of the project sum insured and Rs 25 lakh. The Contractor’s Plant and Machinery rate book is not in these files, so no CPM premium is calculated.
- EAR fire-protection excess for an unprotected site. Below Rs 50 crore the excess is 10% of the claim, subject to the testing-period excess, with an upper limit of Rs 2 crore. At Rs 50 crore and above it is 20% of the claim, the same minimum, and an upper limit of Rs 3 crore. The permissive 2.5% premium discount is not applied. A yes/no fire-protection answer does not establish that the site is unprotected.

### Not calculated

- Earthquake first-loss cover. The percentages are written as alternatives.
- Basic CAR and EAR rate schedules. The tables did not convert into a reliable grid. Status `SOURCE_UNCLEAR`.
- Surrounding property, debris removal, dismantling, and second-hand testing premiums. The factors or minimum rates are visible, and the basic rate or the rating base is not.
- Maintenance and EAR extension-period per-mille rates. The amount they apply to is not stated.
- CAR fire protection. The located annex row does not state a project premium or excess.
- The numeric marine import duty. Status `NOT_IMPLEMENTED`.
- The rest of `master-files/EAR CAR Addons EQ Rate.xlsx` is not used: the STFI rates, the pincode zone list, and the add-on sheets. Add-on selection beyond these tariff clauses is Sprint 4.

### Assumptions and limitations

- Page numbers are unknown. Section labels are the headings recovered from the Word text.
- The workbook's EQ Rate table states no unit. Its rates are read as per mille per annum, the unit of the tariff's earthquake clause.
- The earthquake occupancy is read from a line labelled occupancy, nature of occupancy, or earthquake occupancy, and only the values industrial and non-industrial are accepted.
- A supplied basic rate is not a verified schedule rate. The large-project arithmetic says so in a warning.
- Pro-rata earthquake uses whole months or whole years. A duration in days is `NEEDS_REVIEW`.
- Rupee thresholds are not converted from another currency.
- Discount order is implemented only for the large-project annex, which states the sequence. Other discounts are not stacked.
- The engine does not call a language model and does not decide acceptance.

## Future components

These are not built:

- automatic CAR/EAR classification
- exposure analysis
- the broader add-on engine
- risk and referral assessment
- selective underwriting agents
- underwriting chair and final recommendation

## Tariff source files

- `master-files/CAR.DOC` is the CAR tariff, a legacy Word document.
- `master-files/EAR.DOC` is the EAR tariff, titled All India Tariff, a legacy Word document.
- `master-files/EAR CAR Addons EQ Rate.xlsx` is the add-on and earthquake rate workbook.

These files can be stored on a case. The tariff engine does not modify them. Legacy DOC tariff files are not the Structured Risk parser’s input; the rules were taken from their text and checked against the clauses named above. The earthquake rates are the exception: they are taken from the workbook and checked against its cells by a test.
