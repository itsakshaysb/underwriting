# Underwriting

Local workbench for Contractor’s All Risks (CAR) and Erection All Risks (EAR) submissions.

It reads the submission documents on a case, rates the case against the supplied CAR and EAR tariffs, and sets out an underwriting summary with the evidence for each item. It does not accept, decline, or price a risk. A person decides.

If you are picking this project up, read `HANDOVER.md` first. It maps every module. `OPEN_QUESTIONS.md` lists every point waiting on the project owner, with the default in place today.

## How a case moves

```text
Documents                      upload PDF, DOCX, XLSX, and DOC where LibreOffice is installed
    ↓
Document intelligence          text and tables → facts with evidence
    ↓
Structured risk                36 fields, each EXTRACTED / NOT_PROVIDED / CONFLICT / NEEDS_REVIEW
    ↓
Underwriter inputs             values a person enters; kept apart from extracted facts
    ↓
Earthquake zone                stated zone and pincode list; a disagreement blocks the zone
    ↓
Policy type check              against the CAR jurisdiction clause
    ↓
Exposure list                  fact, where it came from, the tariff clause it relates to
    ↓
Tariff engine                  38 rules: basic rate schedules, earthquake, covers, discounts
    ↓
Add-on engine                  reference positions and the tariff annex of additional covers
    ↓
Premium summary                adds only the lines the tariff engine rated
    ↓
Referral reasons               from recorded states and tariff clauses
    ↓
Language-model commentary      optional, off by default, changes nothing
    ↓
Company limits                 treaty capacity, authority levels, referred risks; each cites its clause
    ↓
Guidance retrieval             the tariff pages and company clauses that bear on the case, with sources
    ↓
Underwriting summary           on the case page and as JSON
    ↓
Language-model council         optional, off by default: engineering, guidelines and treaty, chair
    ↓
Underwriter's decision         recorded with reviewer, notes, and time; never made by the application
    ↓
Printable report               decision, summary, facts with evidence, tariff rules, history
```

No stage calls a language model unless you switch the last one on.

## Install

You need Python 3.11 or newer and Git. On a Mac or Linux:

```bash
git clone https://github.com/itsakshaysb/underwriting.git
```

```bash
cd underwriting
```

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
python3 -m pip install -e ".[dev]"
```

On Windows, use `py -m venv .venv` and `.venv\Scripts\activate` for the two middle steps; the rest is the same. (Tested on Linux with Python 3.11 and 3.13; not tried on Windows.)

The libraries are pypdf, openpyxl, and python-docx. The `dev` extra adds pytest, and the anthropic library that the language-model tests import; nothing is sent to an API unless you switch a step on. No API key is needed.

To fill the application with five fictional cases to look at:

```bash
python3 scripts/seed_demo.py
```

Old Word `.doc` uploads need LibreOffice installed; PDF, DOCX and XLSX do not.

## Run

```bash
python3 -m underwriting
```

Open http://127.0.0.1:8765.

1. Create a case and select CAR or EAR. Under **Case details**, record the project name, broker, date received, and assigned reviewer.
2. Upload documents and choose a document type for each.
3. Choose **Analyze documents**. The page shows each extracted field with its evidence, and lists conflicts and missing fields.
4. Under **Underwriter inputs**, enter anything the documents do not give, such as the rate schedule row or that the risk is in India. The page suggests schedule rows from the project wording; it never selects one.
5. Choose **Run underwriting**. The summary shows the policy type check, earthquake zone, exposures, the premium lines with a total, add-ons, the document checklist, and the referral reasons. **Download as JSON** gives the same summary as data.
6. Under **Underwriter's decision**, record the decision, the reviewer's name, and notes. The case moves to referred or completed. If a document is added or an entered value changes afterwards, the decision no longer stands and has to be recorded again.
7. **Open the printable report** gives one page with the decision, the summary, the facts with their evidence, the tariff rules, and the case history. Use the browser's Print to save it as PDF.
8. **Run tariff evaluation** shows every tariff rule with its inputs, formula, source page, and excerpt.

The home page is a dashboard: counts of cases by policy type and review state, and a table of cases with project, insured, principal, summary status, indicative total, decision, and reviewer. The case page has a sticky bar linking to each section, coloured statuses, and a print layout. The look is light only; `UX_UI_REQUIREMENTS.md` describes it.

Several files can be uploaded in one go. If one of them is refused, none is added.

Cases, their documents, the entered values, the decision, and the history are saved under `data/` and reloaded at the next start. Analyses and summaries are not saved: after a restart they are worked out again from the saved documents and entered values, the first time a case is opened.

## Demonstration data

```bash
python3 scripts/seed_demo.py
```

This fills `data/` with five fictional cases so every screen has something to show: an erection risk with an inspection report, a building with a recorded decision, a case where two documents disagree on the sum insured, a tunnel that crosses the sample treaty limits, and a request letter whose facts are in prose. Add `--reset` to delete `data/` first. Then start the application, open a case, and choose **Run underwriting**.

## Scenarios

```bash
python3 scripts/run_scenarios.py
```

The sixteen scenarios of the project plan, each a fictional submission with a known expected result worked out by hand from the tariff, or an expected uncertainty: a conflict kept, a field flagged, a premium not given. `--markdown` prints the table below. Every scenario also checks that no premium line rests on a rule that is not verified.

| ID | Scenario | What it shows | Result |
| --- | --- | --- | --- |
| CAR-01 | Simple CAR project | A building rated from the schedule, with the earthquake line and third-party cover | Pass |
| CAR-02 | Complex CAR infrastructure project | A river bridge above Rs 100 crore: the annex, annex extras, a company referral | Pass |
| MIX-01 | Ambiguous CAR/EAR project | Opened as EAR with civil works over half the contract: the policy check disagrees | Pass |
| EAR-01 | Simple EAR machinery erection | The EAR proposal form read question by question | Pass |
| EAR-02 | Complex EAR industrial installation | A 120 MW gas turbine with extra testing and a company referral | Pass |
| EAR-03 | EAR testing and maintenance complexity | A testing period in days: flagged, no basic premium made up | Pass |
| INC-01 | Incomplete submission | Missing items listed, no premium | Pass |
| CON-01 | Conflicting sum insured | Both values kept, neither chosen | Pass |
| CON-02 | Conflicting contract value | The policy check cannot be made and says so | Pass |
| EQ-01 | Missing earthquake zone | The earthquake line is not rated and the gap is listed | Pass |
| TST-01 | Missing testing period | No EAR premium without it | Pass |
| ADD-01 | Unsupported extension request | Not-agreed and unlisted covers raise referral reasons | Pass |
| TAR-01 | Unverified tariff provision | A row with no printed rate, and provisions recorded but not priced | Pass |
| BIG-01 | Large-value referral case | A tunnel above the sample treaty capacity crosses five company limits | Pass |
| DOC-01 | Corrupt document | Stored, reported as failed, never read | Pass |
| DOC-02 | Multiple-document submission | Word form, PDF letter, and Excel bill of quantities on one case | Pass |

## Tests

```bash
python3 -m pytest -q
```

209 tests. No test calls a language model.

## Documents the application reads

**The tariff proposal forms.** The CAR and EAR tariffs each print a proposal form. A filled-in copy, as a Word table, typed into Excel, or saved as PDF, is read question by question: parties, description, site, period of insurance, testing and maintenance periods, contract price, sum insured, and the limits for debris removal, surrounding property, third-party liability, plant and machinery, air freight, express freight, additional customs duty, and, on the EAR form, whether earthquake cover is asked for. The questions are listed in `underwriting/document_intelligence/proposal_form.py`, each as printed in the tariff.

**Labelled lines and tables.** Elsewhere, a field is read from a labelled line such as `Sum insured: INR 20000000`, or from a table whose header or first column is a known label. The labels are listed in `underwriting/document_intelligence/extractor.py`.

**Not read.** Facts written in running prose, such as a request letter that says "the contract price is Rs. 45 Crores", are not taken out of the sentence. A person enters them under Underwriter inputs, or accepts them from the optional language-model reading described below.

**Proposal forms saved as PDF.** The PDF has no table, so the form is rebuilt from the positions of the text on each page: columns from where text starts, rows from the gaps between lines, and a row carried on when it breaks across a page. It is used only when enough of the printed questions are found, so an ordinary PDF is not read this way. On the fictional set, the PDF forms give the same facts as the Word forms.

**Legacy Word files.** A `.doc` upload is converted with LibreOffice, when it is installed, and then read like a `.docx`. Without LibreOffice it is stored and reported as not parsed.

Amounts may be written as `Rs. 45,00,00,000`, `Rs. 45,00,00,000/-`, `Rs. 62.5 Crores`, or `Rs. 75 Lakhs`. A vague answer such as `Rs. 9.4 Cr approx.`, `2 years approx.`, or `As per BOQ` is flagged for a person and never turned into a figure. A site address that holds exactly one six-digit number gives the pincode.

To see how much of a set of realistic, fictional submissions is read:

```bash
python3 scripts/evaluate_extraction.py
```

On the nine submissions in `tests/realistic.py` it reads 97 facts correctly, misreads none, and leaves 8 unread, all of them in a prose-only request letter. These are fictional documents written for the test, so the figures show what the reader handles, not how it will do on real submissions.

Labels worth knowing:

- `Risk code` or `Tariff risk code`: the rate schedule row, as a printed risk code (`014043`) or an item id (`CAR-007`).
- `Pincode`: looked up in the workbook’s earthquake zone list.
- `Nature of occupancy`: `Industrial` or `Non-industrial`, for the earthquake rate.
- `Testing period`, `Project duration`: a number and `days`, `months`, or `years`.
- `Debris removal limit`, `Surrounding property limit`, `Third party liability`, `Completely erected value`: money with a currency.

## Knowledge data

The files in `master-files/` are the sources and are never changed:

- `CAR.DOC` and `EAR.DOC`, the tariffs, as legacy Word documents.
- `EAR CAR Addons EQ Rate.xlsx`, with the earthquake rates, the pincode zone list, and the add-on reference sheets.

`scripts/build_knowledge.py` derives everything else from them. It needs LibreOffice.

```bash
python3 scripts/build_knowledge.py
```

It writes:

| Output | What it is |
| --- | --- |
| `knowledge/tariff/CAR/CAR.docx`, `knowledge/tariff/EAR/EAR.docx` | The tariffs converted from `.DOC`, with their tables intact |
| `knowledge/tariff/*/pages.json` | The text of each page of the PDF conversion, for page numbers |
| `underwriting/tariff_engine/data/*_basic_rates.json` | The two basic rate schedules |
| `underwriting/tariff_engine/rules/*.json` | Only the `page` of each rule is rewritten |
| `underwriting/exposure_engine/data/eq_zones.csv` | Pincode to earthquake zone |
| `knowledge/eq_zone/bad_rows.csv` | Workbook rows that were not used, with the reason |
| `underwriting/addon_engine/data/reference_positions.json` | The add-on reference sheets |
| `underwriting/addon_engine/data/additional_covers.json` | The tariff annex of additional covers |

Run it again after you change a file in `master-files/`, for example after correcting the pincode sheet or the add-on positions. The tests check the derived data against the sources.

Page numbers are those of the LibreOffice PDF conversion. They match the index printed in each tariff (CAR rate schedule on page 32, EAR rate schedule on pages 44 to 69). They may differ from the original print elsewhere, and every source says so.

### Pincode list

The Eq Zone sheet gives 20,645 usable pincodes. Six rows are not used and are listed in `knowledge/eq_zone/bad_rows.csv`. For 121 pincodes the sheet gives more than one zone; those are marked `CONFLICT` and give no zone until the sheet is corrected.

### Add-on reference list

The `EAR Addone` and `CAR Addone` sheets say which add-ons are generally given and on what terms. They are reference only. The summary shows the matching entry beside each requested cover and raises a referral reason where the reference says not agreed or refer. It decides nothing, because these positions change from case to case.

## Company knowledge and retrieval

Every insurer has its own underwriting guidelines, authority matrix, and reinsurance treaties. They are confidential, so the application reads them from a folder on the machine it runs on and searches them there. Nothing in this step is sent anywhere.

```bash
UNDERWRITING_COMPANY_KNOWLEDGE=/path/to/folder python3 -m underwriting
```

- With the variable unset, the application uses `./company-knowledge` if it exists, and otherwise a **fictional sample** shipped with it. Everything that comes from the sample is labelled as fictional.
- `UNDERWRITING_COMPANY_KNOWLEDGE=none` uses no company documents.
- `company-knowledge/` is ignored by git, so real documents are not committed by accident.

**Documents.** Markdown, text, Word, or PDF files. Each is split into clauses at its headings, and a numbered heading gives the clause its id (`UWG-4.1`). A short header sets the title, the kind (`GUIDELINE`, `TREATY`, `AUTHORITY`), an id prefix, and whether the document is confidential. A heading that ends in `[CAR]` or `[EAR]` limits its clauses to that policy type. See `underwriting/knowledge_base/sample/` for the layout. In a Word file, headings mark the clauses; in a PDF, numbered headings such as `4.1 Testing period` do, or else each page is one clause. Word and PDF files take their title, kind, prefix, and labels from `catalog.json` in the folder. A document that does not say otherwise is treated as confidential.

**Retrieval.** For each topic a case raises (the nature of the project, each exposure, each add-on asked for, authority and capacity), the application runs one search over the tariff pages and the company clauses, filtered by policy type. The search is Okapi BM25, a standard lexical ranking, written in plain Python. The summary lists the clauses found with their source, the topic they were found for, and the score. The application shows them and does not interpret them.

**Hard limits.** A limit must be applied exactly, so it is a rule and not a search result. `company_rules.json` in the same folder holds the treaty capacity, the treaty period, the third-party limit, the authority levels, and the rate schedule rows that are referred or excluded. Each names the clause that states it. A limit that is crossed becomes a referral reason; nothing is accepted or declined.

## Tariff engine

Rules live in `underwriting/tariff_engine/rules/car.json` and `ear.json`. CAR rules are never applied to an EAR case. Every result carries its inputs, formula, source document, page, section, and excerpt.

Arithmetic uses `decimal.Decimal`. Per mille divides by 1000 and percent by 100. The tariff states no rounding method, so results are exact. Contract value is never used in place of sum insured.

A full evaluation is `SUCCESS` only if every applicable rule succeeds; otherwise it is `PARTIAL` or names what is missing. The premium summary is the place to see what was rated.

### Calculated

- **CAR basic premium.** The rate schedule row gives a minimum rate for the first 3 months and an additional rate for each month beyond. Row 014043 for 18 months is 2.00 + 0.03 × 15 = 2.45 per mille.
- **EAR basic premium.** Column 4 covers the first month plus one month’s testing. Column 5 is charged for each of the next 10 months, column 6 for each month beyond 12, and column 7 for each testing month beyond the first. Air Compressors for 18 months with 3 months of testing is 2.25 + 0.05 × 10 + 0.025 × 6 + 0.30 × 2 = 3.50 per mille.
- **CAR and EAR earthquake**, Zones I to IV, for a period up to 12 months. The rates are from the workbook’s EQ Rate table, which the project owner chose over the rates in the tariff text:

  | Zone | Industrial | Non-industrial |
  | --- | --- | --- |
  | I | 0.5 | 0.25 |
  | II | 0.25 | 0.15 |
  | III | 0.1 | 0.1 |
  | IV | 0.05 | 0.05 |

  The rate is per mille per annum on the sum insured, pro-rata by months over 12 for a shorter period. Each result warns that these rates replace the tariff text rates (Zone I 1.00, Zone II 0.50, Zones III and IV nil).
- **Escalation.** Limited to 50% of the sum insured; half the escalation amount is charged at the basic rate. EAR accepts a percentage only.
- **Debris removal.** The basic rate on the limit selected.
- **Surrounding property.** Half the basic rate on the limit selected.
- **Third-party liability.** The tariff limit (Rs 1 crore up to a Rs 10 crore sum insured; above that, 10% of the completely erected value or Rs 10 crore, whichever is lower), and the basic rate on a requested limit within it.
- **Higher-excess discount** at the stated multiples only (2, 5, 10, 20, 30, 40, 50, 100, above 100). One times the minimum earns nothing. Other multiples are not interpolated.
- **Large projects**, above Rs 100 crore and up to Rs 1500 crore: schedule rate, then volume discount (10%, 15%, or 22½%), then voluntary-excess discount, then a floor of 30% of the basic rate, and the premium on the sum insured. Extra rates for requested additional covers are added in the premium summary: those with a single group code, and debris removal, escalation, third-party liability, and additional customs duty, whose group is taken from the limit on the case.
- **Air freight**: 5% of the indemnity selected. **Additional customs duty**: 2% of the amount selected.
- **CAR jurisdiction**: India and civil works more than 50% of the contract value. **EAR jurisdiction**: India.
- **CPM attachment threshold**: the lower of 5% of the sum insured and Rs 25 lakh.
- **Storage excess**, **EAR fire-protection excess**, **CAR extension claims adjustment**: as stated in the tariff, where the claim-time inputs are given.
- **Earthquake excess discount**: the same scale, on the earthquake premium alone, for a higher earthquake excess. The CAR clause speaks of Zones I and II, so a CAR case in Zone III or IV is flagged.
- **Earthquake cover left out**: in Zones I and II, where the tariff makes it optional, no earthquake premium is charged. Elsewhere the line is rated as before, with a warning.
- **Breakage of glass** (CAR): the CAR rate loaded by 25%. Excess 10% of the sum insured of all glass items.
- **Cross liability** (EAR): 50% of the third-party premium.
- **Express freight, overtime, and holiday wages**: the basic rate on the limit selected.
- **Catalyst during hot testing** (EAR): Rs 20 per mille on its value; excess 5% of the value, minimum Rs 2,50,000.
- **Excess for Acts of God perils**: CAR, the schedule's column 7 with the Zone I and II minimums; EAR, 10% of the claim, minimum the testing period excess, upper limit Rs 5 crore. The summary lists every excess the rules established.

### Not calculated

- Earthquake premium for a period longer than 12 months. The EAR tariff says the rate should be reworked and gives no formula.
- Earthquake first-loss cover. The percentages are written as alternatives.
- Schedule rows that print no rate: those that refer to another item or to the Tariff Advisory Committee.
- Storage at fabricator’s premises, maintenance cover, EAR extension-period rates, dismantling, and second-hand testing. The tariff states a rate without the amount it applies to.
- CAR fire protection, and the numeric marine import duty.
- Annex extra rates whose group depends on something the case does not hold. Surrounding property, automatic reinstatement, and expediting cost are settled when their underwriter inputs are given; otherwise they are listed for a person.
- The workbook’s STFI rates.

### Readings taken

Where the source is not explicit, the reading taken is recorded on the rule and shown with the result:

- The workbook’s EQ Rate table states no unit. Its rates are read as per mille per annum, the unit of the tariff’s earthquake clause.
- EAR testing months beyond the first are charged at column 7 in addition to the period rates, as the column headings state.
- The policy period is counted in whole months. A period in days is `NEEDS_REVIEW`. A testing period of 28 days or fewer counts as the first testing month; a longer one in days is `NEEDS_REVIEW`.
- A provisional schedule rate is rated, with a warning that the tariff refers the final rate to the Committee.
- A schedule row with no clean risk code is selected by its item id and carries a warning.
- The higher-excess discount is applied to the lines charged at the basic rate, not to the earthquake premium.
- On the CAR proposal form, `TOTAL VALUE OF CONSTRUCTION` under the form's sum insured heading is taken as the sum insured.
- On the EAR proposal form, the `Completely Erected value` is taken as the sum insured for rating, because it is the total of the items General Regulation 5 lists. The form's `TOTAL SUM INSURED` also holds the limits of the additional covers and is not used.

Two readings that await the project owner are switches on the rules, off by default:

- `"beyond_full_period": "PRO_RATA"` on an earthquake rule charges the earthquake rate pro-rata for the whole of a period longer than 12 months.
- `"testing_days_per_month": 30` on `ear_basic_rate_schedule` counts every started 30 days of testing as a month.

## Language-model steps

All three are off by default, and none has been run against the live API. They are tested with stand-in clients.

### Commentary on a summary

To switch it on:

```bash
python3 -m pip install -e ".[llm]"
```

```bash
UNDERWRITING_LLM=anthropic python3 -m underwriting
```

It needs Anthropic API credentials in the environment. It runs only when the deterministic stages left something ambiguous, such as a conflict between documents. It is sent a brief of statuses, premium lines, and referral reasons, without party names or document text. Its note appears in its own section, labelled as model-generated. It cannot change a fact, a rate, a premium, or a status.

### Reading values written in prose

```bash
UNDERWRITING_LLM_EXTRACTION=anthropic python3 -m underwriting
```

This sends the text of a case's documents to the API, so switch it on only if that is acceptable. Contact details, and the party names the rule-based reader already found, are replaced with placeholders first; a name it has not found cannot be masked. A button on the case page asks the model about the fields the rule-based reader left empty. The model must return the exact words of each value with the sentence around them. An item is kept only if the quote is in the document, the value is inside the quote, and the value parses with the same parsers the rule-based reader uses. The rest are discarded and counted.

What is kept is a proposal, shown in its own table. It is not a fact and is not used in any calculation. When a person chooses **Accept as entered value**, it becomes an underwriter input, and the quote is written to the case history.

### The council

```bash
UNDERWRITING_LLM_COUNCIL=anthropic python3 -m underwriting
```

A button on the case page asks three language-model roles to comment on a finished summary.

| Role | Reads | A finding is kept only if |
| --- | --- | --- |
| Engineering analyst | the inspection and engineering reports on the case | it quotes words that are in the report |
| Guidelines and treaty analyst | the company clauses retrieval found | it cites a clause it was given |
| Chair | the rule-based results and the checked findings | a figure that is not in its material is flagged |

Completeness, tariff, and coverage are not given to a model, because the rules already work them out exactly.

Before anything is sent, party names and contact details are replaced with placeholders, and nothing is sent if a known name is still found afterwards. The page shows what was sent. A role with nothing to read is skipped. The council changes nothing in the summary and does not decide.

Sending retrieved clauses to an outside model means their text leaves the machine. For a real treaty, use a model hosted on the company's own server; `agents/claude_client.py` is the one place the call is made.

## Limits

- Retrieval is lexical. It finds a clause by the words it shares with the case, not by meaning, so a clause written in different words can be missed.
- One user, on one machine, with no sign-in. `data/cases.json` and the uploaded files are plain files.
- Legacy `.doc` uploads are read only where LibreOffice is installed.
- A proposal form saved as PDF is read only when its text keeps its columns. A scanned PDF is not read; OCR is not used.
- The executive overview deck in the repository root is regenerated by `scripts/generate_car_ear_executive_pptx.py`.

## Security

The application is meant to run on one machine and listens on `127.0.0.1` only.

- A form post that a browser marks as coming from another site, or from another port on the machine, is refused.
- The request body is limited to ten full uploads, checked before it is read. A file is accepted only when its first bytes match its type.
- Every page is sent with a content security policy that allows no scripts, and with frame and type-sniffing protection.
