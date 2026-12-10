# Handover

This file is for whoever works on the project next, person or coding assistant. It says what was built, where each piece lives, the rules the code keeps, and what is still open. Read `AGENTS.md` for the project rules, `README.md` for what the project does and how to run it, and `docs/REFERENCE.md` for the full detail of every stage. The project is under the AGPL-3.0 licence (`LICENSE`).

Last updated: 23 November 2026.

## Where the project stands

The full pipeline in `PROJECT_SPEC.md` section 9 is built, from document upload to an underwriting summary. Every stage is deterministic. The three language-model steps are optional, off by default, and cannot change a result.

All 214 tests pass, and all 16 planned scenarios pass (`python3 scripts/run_scenarios.py`). `OPEN_QUESTIONS.md` lists every point waiting on the project owner.

```bash
python3 -m pip install -e ".[dev]"
```

```bash
python3 -m pytest -q
```

```bash
python3 -m underwriting
```

## What changed in this round of work

The work is on branch `claude/dreamy-dijkstra-2103jz`, on top of the earlier Sprint 1 to 3 work.

### 1. Earthquake rates from the workbook

The project owner chose the EQ Rate table in `master-files/EAR CAR Addons EQ Rate.xlsx` over the rates in the tariff text.

- The rate depends on the zone and on an industrial or non-industrial occupancy, for CAR and EAR.
- New extracted field `earthquake_occupancy`. Without it the earthquake rule returns `MISSING_INPUT`.
- The CAR earthquake rule, held for review before, is now calculated.
- Each result carries a warning that the workbook rates replace the tariff text rates.

### 2. Basic premium from the rate schedules

The earlier work read the legacy `.DOC` tariffs as raw bytes, which scrambled the tables, so the basic rate schedules were marked `SOURCE_UNCLEAR`. Converting the files with LibreOffice gives clean tables.

- `scripts/build_knowledge.py` rebuilds all derived data from `master-files/`.
- `knowledge/` holds the converted tariffs and their page text.
- CAR and EAR basic rate rules are calculated from the schedule row selected for the case.
- Escalation, debris removal, surrounding property, and third-party liability are charged at that basic rate.
- Above Rs 100 crore the schedule rate feeds the large-project net rate, which now returns a premium.
- Rules carry a page number from the converted tariff. Before, every page was null.

### 3. The rest of the pipeline

- Underwriter inputs: a form of values a person enters.
- Earthquake zone by pincode.
- Policy type check, exposure list, add-on engine, premium summary, referral reasons.
- Underwriting summary on the case page and at `/cases/{id}/summary.json`.
- Optional language-model commentary.
- Cases are saved to `data/cases.json` and reloaded at start.
- Case status now moves: `DRAFT` → `RECEIVED` on upload → `READY_FOR_ANALYSIS` after document analysis.

### 4. Reading the tariff proposal forms

A test on fictional submissions laid out on the tariff's own proposal forms showed the reader took 0 of 57 facts from them. `document_intelligence/proposal_form.py` now reads those forms question by question. See "Document reading" below for the figures.

### 5. The reviewer's side and the remaining gaps

- The underwriter's decision is recorded with reviewer, notes, and time. Case status moves to `UNDERWRITING_REVIEW`, `REFERRED`, or `COMPLETED`. A decision no longer stands once the case changes.
- Every case keeps a history, saved with the case.
- A printable report at `/cases/{id}/report`, and a dashboard on the home page.
- Several files per upload. Legacy `.doc` files are read through LibreOffice where it is installed.
- Above Rs 100 crore, the annex group for debris removal, escalation, third-party liability, and additional customs duty is taken from the limit on the case.
- Two pending tariff readings are switches on the rules, off by default.
- Optional language-model reading of prose, as proposals that a person must accept.

### 6. Company knowledge, retrieval, and the council

The project owner asked for retrieval because every insurer has its own guidelines and reinsurance treaties, which are confidential and stay on its server. The project is a demonstration for the owner's CV, and uses a commercial model through its API; the ideal is a model on the company's server.

- `knowledge_base/` reads a company's documents from a folder on the machine, splits them into clauses, and searches them with BM25 beside the tariff pages. A fictional sample ships with the application.
- `knowledge_base/company_rules.py` applies the company's hard limits exactly and cites the clause for each.
- `agents/council.py` is three language-model roles, off by default: engineering analyst, guidelines and treaty analyst, chair.
- `privacy/masking.py` replaces names and contact details with placeholders before anything is sent.
- `scripts/seed_demo.py` fills `data/` with five fictional cases.

### 7. Finishing the build

- Security: cross-site and oversized requests refused, protective headers on every page.
- Tariff provisions the source states plainly: the earthquake excess discount and opt-out, breakage of glass, cross liability, express freight, catalyst during hot testing, the excess for Acts of God perils, and three more annex tiers. Each rule quotes its clause.
- Proposal forms saved as PDF, read from the page layout (`document_intelligence/pdf_layout.py`).
- Company documents in Word and PDF; case details (project, broker, date received, reviewer).
- The sixteen scenarios of the project plan (`tests/scenarios.py`), each with a hand-worked expected result.
- A cleaner interface (`ui.py`): status badges, print layout. No scripts.
- The executive deck regenerated to describe what is built.

### 8. The restyle from Cursor, merged

- Cursor's Apple-style look is now the one style sheet in `ui.py`, and every page goes through `ui.page()`. It is light only.
- Fixed from a browser check: sideways scrolling, a missing `lang`, an h1 that said only "EAR", no way to move around the long case page (now a sticky section bar), and links under 24px.
- `UX_UI_REQUIREMENTS.md` holds the rules for the pages, the ids the tests read, the design in place, and the next improvements. `scripts/audit_pages.js` checks the pages in a browser at 1440px and 1280px. The pages are for desktop screens only; phones are not a target.
- After a restart, a case's analysis and summary are worked out again from the saved documents and entered values (`CaseStore._restore`). The history says what had been run. If the result differs from the saved one, the dashboard is updated and the history records it.
- Errors are pages with a link back.

## Map of the code

```text
underwriting/
├── app.py                     HTTP server, pages, the input form. Standard library only.
├── store.py                   CaseStore: cases, documents, entered values, saved to data/cases.json
├── models.py                  Case, Document, PolicyType, CaseStatus, DocumentType
├── manual_inputs.py           The fields a person may enter, their checks, how they apply to tariff inputs
├── ui.py                      Page shell page(), style sheet, top bar, section bar, status badges, Indian grouping of amounts
├── document_intelligence/     Parsers, label-based extraction, facts with evidence, conflict handling
│   ├── extractor.py           LABELS (label → field) and the merge rules
│   ├── proposal_form.py       Reads the proposal forms printed in the tariffs, question by question
│   ├── pdf_layout.py          Rebuilds a proposal form saved as PDF from the page layout text
│   ├── values.py              Typed values and their parsers
│   └── models.py              FIELD_LABELS, StructuredRisk, Fact, Evidence
├── tariff_engine/
│   ├── rules/car.json, ear.json     The rules: method, inputs, rates, conditions, source excerpt, page
│   ├── data/*_basic_rates.json      DERIVED: the rate schedules
│   ├── rule_loader.py         Validates rules. Rejects a page number without page_source
│   ├── rule_evaluator.py      One function per calculation method
│   ├── schedule.py            Loads a schedule, finds a row, suggests rows
│   ├── basic_rate.py          CAR and EAR basic rate arithmetic
│   ├── engine.py              evaluate(): eligibility first, schedule rate derived, then the rest
│   ├── structured.py          StructuredRisk → EvaluationInputs. Only clean extracted values pass
│   └── report.py              HTML for a tariff run
├── exposure_engine/
│   ├── zones.py               Pincode lookup, and resolve_zone() which never picks between sources
│   ├── exposure.py            The exposure list
│   └── data/eq_zones.csv      DERIVED: pincode → zone
├── classifier/policy.py       Selected policy type against the CAR jurisdiction clause
├── addon_engine/
│   ├── engine.py              Matches requested covers to the reference list and the tariff annex
│   └── data/*.json            DERIVED: reference positions, annex of additional covers
├── referral/assessment.py     Referral reasons
├── agents/
│   ├── claude_client.py       The one Messages API call both optional steps share
│   ├── commentary.py          Optional note on a summary. Off unless UNDERWRITING_LLM=anthropic
│   ├── proposals.py           Optional reading of prose, as checked proposals. Off unless
│   │                          UNDERWRITING_LLM_EXTRACTION=anthropic
│   └── council.py             Optional three-role council. Off unless UNDERWRITING_LLM_COUNCIL=anthropic
├── knowledge_base/
│   ├── corpus.py              Clauses from the tariff pages and from a company's folder of documents
│   ├── retriever.py           Okapi BM25 in plain Python; runs in the process
│   ├── guidance.py            One search per topic the case raises; returns clauses with sources
│   ├── company_rules.py       Hard limits (treaty capacity, authority, referred risks), applied exactly
│   └── sample/                FICTIONAL guidelines, treaty summary, authority matrix, and limits
├── privacy/masking.py         Placeholders for names and contact details before text leaves the machine
└── chair/
    ├── summary.py             build_inputs() and build_summary(): runs every stage after document reading
    ├── premium.py             Adds the premium lines the engine rated
    ├── checklist.py           Documents generally asked for
    └── report.py              HTML for the summary

scripts/build_knowledge.py     Rebuilds everything marked DERIVED from master-files/. Needs LibreOffice.
knowledge/                     Converted tariffs, page text, and the list of unusable pincode rows
master-files/                  The sources. Never edit these from code.
tests/                         One file per area; test_knowledge.py locks derived data to its source
tests/realistic.py             Fictional submissions on the tariff's own proposal forms, with known answers
scripts/evaluate_extraction.py Prints what the reader gets right, flags, and leaves unread on those submissions
scripts/seed_demo.py           Fills data/ with five fictional demonstration cases
scripts/run_scenarios.py       Runs the sixteen planned scenarios and prints a table
tests/scenarios.py             The sixteen scenarios, each with its hand-worked expected result
tests/fixtures/                Two proposal forms saved as PDF, made from the Word forms with LibreOffice
```

The entry point for a full run is `CaseStore.run_underwriting(case_id)` in `store.py`, which calls `build_summary()` in `chair/summary.py`. Read that function first; it shows the order of the stages in about thirty lines.

## Rules the code keeps

These come from `AGENTS.md`. Please keep them when changing anything.

1. **Nothing is invented.** A rate, excess, limit, or provision comes from a file in `master-files/`. If the source does not settle something, the result is `MISSING_INPUT`, `NEEDS_REVIEW`, `NOT_APPLICABLE`, or `INVALID_INPUT`, with the reason, and no premium.
2. **Two sources that disagree are never chosen between.** Documents that give different values produce `CONFLICT`. A stated earthquake zone that differs from the pincode list blocks the zone. A risk code printed on two schedule rows returns neither. Two reference add-ons that match equally return neither.
3. **Facts, entered values, and derived values are kept apart.** An extracted fact has evidence. A value a person enters is recorded in `EvaluationInputs.manual` and shown as entered by the underwriter. A value the code works out, such as a zone from a pincode or a basic rate from a schedule row, is recorded in `EvaluationInputs.derived`.
4. **CAR and EAR are separate.** Separate rule files, separate schedules, separate add-on lists, separate annex rows. A CAR rule asked of an EAR case is `RULE_NOT_FOUND`.
5. **Derived data is rebuilt, not edited.** Change the file in `master-files/`, then run `scripts/build_knowledge.py`. The tests in `tests/test_knowledge.py` compare the derived data with the sources and will fail if they drift.
6. **Money and rates use `decimal.Decimal`.** No floats. Results are not rounded, because the tariff states no rounding method.
7. **Every rule result names its source**: document, page, section, excerpt. A page is given only with `page_source` pointing at `knowledge/tariff/*/pages.json`.
8. **The summary never accepts or declines.** Its status is `INFORMATION_INCOMPLETE`, `REFERRAL_TRIGGERS_PRESENT`, or `READY_FOR_UNDERWRITER_REVIEW`.
9. **A language model is never a source.** Its output is stored apart from every fact and figure, and each kind is checked before it is shown: a prose proposal must quote the document, an engineering finding must quote the report, a guidelines finding must cite a clause it was given, and a figure that is not in the material is dropped or flagged. No test calls a model.
9a. **Names are masked before text leaves the machine.** `privacy/masking.py` replaces party names and contact details with placeholders, and nothing is sent if a known name survives.
9b. **A company limit is a rule, not a search result.** Retrieval finds and cites clauses; `company_rules.json` holds the limits that must be applied exactly, each with its clause id.
9c. **Sample company content is labelled fictional** wherever it appears. Real company documents go in a folder outside the repository.
10. **Tests carry the arithmetic in a comment** next to each expected figure, so a reader can check it by hand.

## How to do common changes

**Add a label the extractor should recognise.** Add it to `LABELS` in `document_intelligence/extractor.py`.

**Add an extracted field.** Add it to `FIELD_LABELS` and `StructuredRisk` in `document_intelligence/models.py`, give it a parser in `_PARSERS` and labels in `LABELS`, and map it in `tariff_engine/structured.py` if the tariff engine needs it.

**Add a field a person can enter.** Add a `ManualField` to `FIELDS` in `manual_inputs.py` and a branch in `_set()`. The form picks it up.

**Add a tariff rule.** Add an object to `rules/car.json` or `rules/ear.json` with an excerpt copied from the tariff. If it needs new arithmetic, add a method name to `_METHODS` in `rule_loader.py` and a function in `rule_evaluator.py`. Run `scripts/build_knowledge.py` to fill in the page. `test_rule_excerpts_occur_in_the_tariff_files` checks the excerpt is really in the source.

**Add a premium line to the summary.** Add it to `_STANDARD` or `_LARGE` in `chair/premium.py`.

**Change how a page looks.** Read `UX_UI_REQUIREMENTS.md`. Change `STYLE` in `ui.py` rather than the markup where you can, keep every element id with its text, then run the tests and `node scripts/audit_pages.js`.

**Change an add-on position or fix the pincode sheet.** Edit the workbook in `master-files/`, run `scripts/build_knowledge.py`, and run the tests.

## Readings taken where the source is not explicit

Each of these is recorded on the rule and shown with the result. The project owner should confirm them.

| Reading | Where |
| --- | --- |
| The workbook's EQ Rate table states no unit; read as per mille per annum | `rules/*.json`, earthquake rules |
| Earthquake premium is not calculated for a period longer than 12 months | `rate_calculator.year_fraction` |
| EAR testing months beyond the first are charged at column 7 in addition to the period rates | `basic_rate.ear_basic_rate` |
| A testing period of 28 days or fewer is the first testing month; longer in days needs review | `rule_evaluator._testing_months` |
| A policy period in days needs review; periods are whole months | `basic_rate.whole_months` |
| A provisional schedule rate is rated, with a warning | `rule_evaluator._schedule_rate` |
| One times the minimum excess earns no discount | `rule_evaluator._excess_discount` |
| The higher-excess discount applies to lines at the basic rate, not to earthquake | `chair/premium.py` |
| Rate-on-limit covers apply up to Rs 100 crore; above it the annex net rate applies | `rule_evaluator._rate_on_limit` |
| CAR form: `TOTAL VALUE OF CONSTRUCTION` is the sum insured | `proposal_form.QUESTIONS` |
| EAR form: `Completely Erected value` is the sum insured for rating; the form's `TOTAL SUM INSURED` is not used | `proposal_form.QUESTIONS` |
| A six-digit number in the site address is the pincode, when there is exactly one | `extractor._pincodes_in_locations` |

## What is still open

Decisions for the project owner:

0. `OPEN_QUESTIONS.md` is the full list, with the default in place for each and how to apply an answer. The points below are the main ones.
1. Confirm the readings in the table above. The two that change figures most are the earthquake premium beyond 12 months and the EAR testing-month reading. Earthquake beyond 12 months and testing days are already switches on the rules.
2. The Eq Zone sheet has 6 unusable rows (`knowledge/eq_zone/bad_rows.csv`) and 121 pincodes with more than one zone. Both are marked and give no zone until the sheet is corrected.
3. Whether the language-model commentary should be used at all, and whether a brief of statuses and figures may leave the machine.

Document reading, measured on the fictional submissions in `tests/realistic.py`:

- Before the form reader, the app read 0 of 57 facts from the tariff's own proposal forms. It now reads 65 correctly, misreads none, and leaves 8 unread.
- All 8 unread facts are in a request letter written in running prose. Reading prose is the next gap. It is the one place a language model would earn its keep: asked to quote the sentence for each value, with the quote checked against the document before the value is accepted.
- A proposal form saved as PDF loses its table and is not read as a form.
- These documents were written for the test. Real submissions, with names removed, are still needed to know how the reader does in practice.

Not built:

1. Annex extra rates for covers whose group depends on something the case does not hold: surrounding property (with or without FLEXA), automatic reinstatement, expediting cost. They are listed for a person. The tiers that a limit settles are in `addon_engine.engine.TIERS`.
2. Rates the tariff states without the amount they apply to: storage at fabricator's premises, maintenance cover, extension-period rates, dismantling, second-hand testing.
3. Earthquake first-loss cover, and the earthquake higher-excess discount.
4. Reading a scanned PDF. OCR is not used. A proposal form saved as PDF is read when its text keeps its columns.
5. OCR for scanned PDFs.
6. Sign-in, more than one user, or a database. Cases are one JSON file.
7. A per-case override of an add-on reference position.
8. The workbook's STFI rates. Its Terrorism and Installments sheets are empty.

Known to be stale:

- `CAR_EAR_Underwriting_Executive_Overview.pptx` and `.pdf`, and `scripts/generate_car_ear_executive_pptx.py`, describe the project before this round of work.

Not verified:

- The three language-model steps (`agents/commentary.py`, `agents/proposals.py`, `agents/council.py`) are tested with stand-in replies, and the call in `agents/claude_client.py` was checked against the installed SDK's signature. None has been run against the live API.
