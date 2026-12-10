# CAR/EAR Underwriting Workbench

A working prototype that helps an insurance underwriter assess construction and erection projects in India.

You give it a project's insurance submission: the proposal form, letters, bills of quantities and reports. It reads them and rates the project against the CAR and EAR tariffs. It then shows the premium, what is missing, and what needs a senior's attention. For every figure it shows where it came from: the page of the document, or the clause and page of the tariff.

**It does not decide.** It never accepts, declines or quotes a risk. A person reads the summary and records the decision.

> **Status:** a working prototype and demonstration, tested on fictional submissions. Some tariff readings are still waiting on the project owner ([OPEN_QUESTIONS.md](OPEN_QUESTIONS.md)), so do not use its premiums for real business yet.

## Contents

- [Words you will meet](#words-you-will-meet)
- [What it does, and what it does not do](#what-it-does-and-what-it-does-not-do)
- [Quick start](#quick-start)
- [Using it, step by step](#using-it-step-by-step)
- [How a case moves](#how-a-case-moves)
- [How it decides](#how-it-decides)
- [What the statuses mean](#what-the-statuses-mean)
- [Your data stays on your machine](#your-data-stays-on-your-machine)
- [Checking that it works](#checking-that-it-works)
- [Where to read more](#where-to-read-more)
- [Licence](#licence)

## Words you will meet

| Word | Meaning |
| --- | --- |
| **CAR** | Contractor's All Risks: insurance for a construction project (buildings, roads, bridges, tunnels) |
| **EAR** | Erection All Risks: insurance for installing machinery and plant (turbines, compressors, transformers) |
| **Tariff** | The rule book that sets the rates and conditions for CAR and EAR. This project uses the two tariff documents in `master-files/` |
| **Sum insured** | The value the policy covers. The premium is worked out on it |
| **Rate schedule row** | The line in the tariff's table of rates that matches the kind of project, for example "RCC building, 5 to 10 storeys" |
| **Per mille (‰)** | Per thousand. A rate of 2.63‰ on ₹48 crore is ₹12,62,400 |
| **Earthquake zone** | India is divided into zones I to IV. The zone comes from the site's pincode and changes the earthquake premium |
| **Excess** | The part of each claim the insured pays. A higher excess can earn a discount |
| **Add-on** | An extra cover asked for, such as debris removal or third-party liability |
| **Referral** | A reason the case should be looked at by someone with more authority |

## What it does, and what it does not do

It **does**:

- read proposal forms, letters, tables and reports in PDF, Word and Excel, and keep the page and text each value came from
- work out the premium from the tariff, line by line, showing the formula and the clause for each line
- find the earthquake zone from the pincode
- check that the project is really CAR or really EAR, using the tariff's own test
- compare the add-ons asked for with a reference list of what is usually agreed
- list every reason for a referral, each with where it comes from
- record the underwriter's decision, keep a history of the case, and print a report

It **does not**:

- make the decision
- guess. A value that is missing, unclear, or given differently by two documents is shown as such and is not used
- send anything anywhere, unless you switch on one of the optional language-model steps
- read scanned documents (there is no OCR)

## Quick start

You need **Python 3.11 or newer** and **Git**.

On a Mac or Linux:

```bash
git clone https://github.com/itsakshaysb/underwriting.git
cd underwriting
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e ".[dev]"
python3 scripts/seed_demo.py          # five fictional cases to look at
python3 -m underwriting               # starts the application
```

Then open **http://127.0.0.1:8765** in a browser.

On Windows, use `py -m venv .venv` and `.venv\Scripts\activate` instead of the third and fourth lines. (Tested on Linux; not yet tried on Windows.)

No API key is needed. Old Word `.doc` files can be uploaded only if LibreOffice is installed; PDF, DOCX and XLSX work without it.

## Using it, step by step

1. **Create a case** and choose CAR or EAR. Under **Case details**, note the project name, broker, date received and reviewer.
2. **Upload the documents** and choose a type for each (proposal, bill of quantities, inspection report and so on).
3. Choose **Analyze documents**. Each value found is shown with the page and the words it came from. Conflicts and gaps are listed.
4. Under **Underwriter inputs**, fill in what the documents do not give. The rate schedule row is usually needed here. The page suggests the closest rows but never picks one.
5. Choose **Run underwriting**. The summary shows:
   - the premium, line by line, with a total
   - the earthquake zone and the CAR/EAR check
   - the exposures and the add-ons
   - the missing documents and the referral reasons
6. Under **Underwriter's decision**, record the decision, your name and notes.
7. **Open the printable report** for a one-page record you can save as PDF.

If a document is added or an input is changed after a decision, the decision is withdrawn automatically. The history says why.

## How a case moves

The whole journey of a case, from upload to report. [How it decides](#how-it-decides) explains each check.

```text
Documents                      upload PDF, DOCX, XLSX, and DOC where LibreOffice is installed
    ↓
Document intelligence          text and tables → facts with evidence
    ↓
Structured risk                38 fields, each EXTRACTED / NOT_PROVIDED / CONFLICT / NEEDS_REVIEW
    ↓
Underwriter inputs             values a person enters; kept apart from extracted facts
    ↓
Earthquake zone                stated zone and pincode list; a disagreement blocks the zone
    ↓
Policy type check              against the CAR jurisdiction clause
    ↓
Exposure list                  fact, where it came from, the tariff clause it relates to
    ↓
Tariff engine                  47 rules: basic rate schedules, earthquake, covers, discounts
    ↓
Add-on engine                  reference positions and the tariff annex of additional covers
    ↓
Premium summary                adds only the lines the tariff engine rated
    ↓
Company limits                 treaty capacity, authority levels, referred risks; each cites its clause
    ↓
Guidance retrieval             the tariff pages and company clauses that bear on the case, with sources
    ↓
Referral reasons               from recorded states, tariff clauses and company limits
    ↓
Language-model commentary      optional, off by default, changes nothing
    ↓
Underwriting summary           on the case page and as JSON
    ↓
Language-model council         optional, off by default: engineering, guidelines and treaty, chair
    ↓
Underwriter's decision         recorded with reviewer, notes, and time; never made by the application
    ↓
Printable report               decision, summary, facts with evidence, tariff rules, history
```

Nothing calls a language model unless you switch it on. The optional steps are described in [Language-model steps](docs/REFERENCE.md#language-model-steps).

## How it decides

The application checks a case in a fixed order.

**1. Read the documents.** Each document is opened, its type recognised, and its labelled values found ("Sum insured", "Period", "Pincode"…). The values from all documents are then combined:

- the same value in several documents is used, with every source shown
- different values become a **conflict**, and none of them is used
- a value that cannot be read clearly is marked **needs review** and is not used

**2. Settle the inputs.**

- **Which value wins:** what the underwriter entered, then what the documents agree on, then what the application works out from its own data. When two sources disagree, nothing is chosen and a person is asked.
- **The earthquake zone** comes from, in order:
  1. a zone the underwriter entered
  2. a zone stated in the documents. If the pincode list gives a different zone, that is a conflict and no zone is used
  3. the zone the pincode list gives for the site's pincode

**3. Apply the tariff.**

- **Eligibility comes first.** The risk must be in India, and for CAR the civil works must be more than half the contract value. If eligibility fails, no premium is calculated.
- **The size of the project sets the method:**

  | Sum insured | Method |
  | --- | --- |
  | Up to ₹100 crore | The normal rate schedule |
  | ₹100 to ₹1,500 crore | The tariff's large-project rates |
  | Above ₹1,500 crore | Out of tariff; no premium |

- **The basic rate comes from the rate schedule row:**
  - **CAR:** the row's rate for the first 3 months, plus its monthly rate for each month after that
  - **EAR:** the row's rates for the first month, the following months, and each testing month
- **The other lines use the basic rate:**
  - debris removal: the full basic rate on its limit
  - surrounding property: half the basic rate on its limit
  - third-party liability, escalation, freight and so on, as the tariff states each one
  - earthquake: its own rate by zone, industrial or non-industrial
- **Discounts** for a higher excess come next.
- **The total adds up only the lines that could be rated.** A line missing an input shows what is missing and is not charged. Nothing is filled in by guesswork.

**4. Collect the referral reasons**, each with its source:

- conflicting or unclear facts, and unreadable documents
- a CAR/EAR mismatch, or an earthquake-zone conflict
- out of tariff, and tariff rules that need review
- add-ons the reference list marks "not agreed" or "refer"
- company limits crossed
- missing documents

**5. Set the status**, taking the first that fits:

1. information missing, or no basic premium: **INFORMATION_INCOMPLETE**
2. any referral reason: **REFERRAL_TRIGGERS_PRESENT**
3. otherwise: **READY_FOR_UNDERWRITER_REVIEW**

**6. A person decides.**

### An example

A fictional 9-storey residential tower in Ranchi. The proposal form gives a sum insured of ₹48 crore, 24 months, debris removal limit ₹50 lakh, surrounding property ₹1 crore, pincode 835205. The underwriter enters rate schedule row 014043 (RCC building, 5 to 10 storeys), civil works ₹40 crore, non-industrial.

| Step | Result |
| --- | --- |
| Earthquake zone | Pincode 835205 gives Zone IV |
| CAR check | Civil works are 88.89% of the contract value, more than half: CAR is right |
| Basic rate | 2.00‰ for the first 3 months + 0.03‰ × 21 more months = **2.63‰** |
| Basic premium | ₹48 crore × 2.63‰ = ₹12,62,400 |
| Debris removal | ₹50 lakh × 2.63‰ = ₹13,150 |
| Surrounding property | ₹1 crore × 1.315‰ = ₹13,150 |
| **Total** | **₹12,88,700** |
| Not charged | Earthquake, because the project is longer than 12 months and the tariff gives no formula for that (open question A1) |
| Referral reasons | The earthquake line; no excess multiple given, so no discount; four expected documents not on the case |
| Status | REFERRAL_TRIGGERS_PRESENT. The underwriter decides |

The demonstration's tower case also enters twice the minimum excess, which earns a discount, so its total on screen is ₹12,24,265.

## What the statuses mean

**A value read from the documents**

| Status | Meaning |
| --- | --- |
| EXTRACTED | Found and used, with its source shown |
| NOT_PROVIDED | Not found in any document |
| CONFLICT | Documents give different values. None is used until a person decides |
| NEEDS_REVIEW | Found but not clear enough to use, such as "approx." or "as per BOQ" |

**The case**

| Status | Meaning |
| --- | --- |
| DRAFT | Created, no documents yet |
| RECEIVED | Documents uploaded |
| READY_FOR_ANALYSIS | Documents read, ready for the underwriting run |
| UNDERWRITING_REVIEW | Summary run, waiting for the underwriter (or decided "awaiting information") |
| REFERRED | Decided: referred to higher authority |
| COMPLETED | Decided: proceed to quote, or decline |

**The underwriter's decision:** PROCEED_TO_QUOTE, REFER_TO_HIGHER_AUTHORITY, AWAITING_INFORMATION or DECLINE.

## Your data stays on your machine

- The application runs only on your own computer (`127.0.0.1`). Nobody else can open it.
- Cases and uploaded files are saved in the `data/` folder, which is not uploaded to GitHub.
- A company's own guidelines and reinsurance treaties are read from a folder on the machine and searched there. Without one, a **fictional** sample is used and labelled as fictional. See [docs/REFERENCE.md](docs/REFERENCE.md#company-knowledge-and-retrieval).
- **Optional language-model steps** (Claude API) can add a commentary, read values written in sentences, or run a three-role review. They are all **off** unless you switch them on. When they are on:
  - names and contact details are masked before anything is sent
  - their output can never change a fact, rate, premium, status or decision

## Checking that it works

```bash
python3 -m pytest -q                      # 214 automated tests; none calls a language model
python3 scripts/run_scenarios.py          # 16 fictional cases with hand-worked expected results
python3 scripts/evaluate_extraction.py    # how well documents are read (97 of 105, none wrong)
node scripts/audit_pages.js               # checks the pages in a browser, with the app running (needs Playwright)
```

## Where to read more

| Document | Read it if you want to… |
| --- | --- |
| [docs/REFERENCE.md](docs/REFERENCE.md) | know every tariff rule, document format, setting and limit in detail |
| [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md) | see what is waiting on the project owner, and what the application does meanwhile |
| [HANDOVER.md](HANDOVER.md) | change the code: a map of every module and the rules the code keeps |
| [UX_UI_REQUIREMENTS.md](UX_UI_REQUIREMENTS.md) | change how the pages look |
| [AGENTS.md](AGENTS.md) | know the rules that AI coding assistants (Cursor, Claude Code) must follow here |
| [PROJECT_SPEC.md](PROJECT_SPEC.md) | read the original plan |

## Licence

Copyright © 2026 Akshay S B.

This project is free software under the **GNU Affero General Public License, version 3** (AGPL-3.0-only). The full terms are in [LICENSE](LICENSE). In plain words:

- You may use it, study it, change it and share it.
- If you share it, or anything built from it, you must share the full source code under the same licence.
- If you change it and let other people use your version over a network, as a web application, you must offer them its source code too.
- So it can be built on only in projects that are themselves open source under this licence. It cannot be taken into closed-source software.
- It comes with no warranty, and it is not insurance advice.

This summary is not legal advice. The licence text decides.

**Not covered by this licence:**

- **The source documents in `master-files/`:** the CAR and EAR tariffs, and the earthquake-rate, pincode and add-on workbook. The same goes for the data built from them (`knowledge/`, the rate schedules, the pincode list, the add-on lists) and the tariff text quoted in the rule files. These belong to their owners. Anyone reusing this project must have the right to use them, or replace them with their own.
- **The `.cursor/` folder:** a third-party toolkit for the Cursor editor, under its own MIT licence (`.cursor/LICENSE`).

The sample company documents in `underwriting/knowledge_base/sample/` are fictional and are covered by this licence.

Contributions are accepted under the same licence.
