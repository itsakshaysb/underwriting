# AGENTS.md

## Project

This project is an AI-assisted underwriting workflow for Contractor’s All Risks (CAR) and Erection All Risks (EAR) insurance.

The project is being built incrementally. Do not implement future phases unless explicitly instructed.

## Core principles

### 1. Source authority

The supplied CAR and EAR tariff documents are authoritative for tariff-related information.

Never invent:

- tariff rates
- excesses
- limits
- eligibility conditions
- discounts
- loadings
- policy provisions

If the supplied documents do not establish an answer, return UNKNOWN or flag the item for review.

### 2. Separate facts from judgment

The system must maintain a strict distinction between:

- extracted facts
- source evidence
- deterministic rules
- classification
- underwriting judgment
- LLM-generated reasoning

Do not mix these layers.

### 3. Evidence

Important extracted information must eventually be traceable to its source.

The intended evidence structure is:

- document name
- page number
- section/clause where available
- extracted value
- supporting text

Do not fabricate page numbers or citations.

### 4. LLM limitations

LLMs must not be treated as the source of truth for tariff calculations.

An LLM may:

- interpret ambiguous information
- summarize documents
- identify missing information
- explain underwriting considerations
- assist with complex reasoning

An LLM must not silently override deterministic tariff rules.

### 5. Missing information

Never guess missing underwriting information.

Use explicit states such as:

- UNKNOWN
- NOT_PROVIDED
- NEEDS_REVIEW

### 6. CAR and EAR

CAR and EAR must be represented as separate policy types.

Do not assume that a CAR rule automatically applies to EAR or vice versa.

Where the tariff treatment differs, maintain separate rules.

### 7. Incremental development

Build only what is requested in the current sprint.

Do not introduce:

- unnecessary frameworks
- unnecessary databases
- autonomous agents
- vector databases
- machine-learning models
- complex cloud infrastructure

unless explicitly requested.

### 8. Code quality

Prefer:

- small modules
- clear naming
- typed data structures
- readable code
- testable functions
- simple architecture

Avoid unnecessary abstraction.

### 9. Testing

Every meaningful piece of functionality should have a test.

Tests must not rely on an LLM unless explicitly required.

### 10. Current scope

The pipeline in `PROJECT_SPEC.md` is built end to end. `HANDOVER.md` maps the code and lists the rules it keeps. `OPEN_QUESTIONS.md` lists every point waiting on the project owner, with the default in place today. Read both before changing anything.

Do not settle an item in `OPEN_QUESTIONS.md` yourself. Keep the default until the project owner answers.

Built:

- cases, document upload, CAR/EAR selection, saved cases
- document reading into structured risk with evidence
- underwriter-entered inputs, kept apart from extracted facts
- earthquake zone by pincode
- policy type check, exposure list
- deterministic tariff engine, including the basic rate schedules
- add-on matching against the reference list and the tariff annex
- premium summary, referral reasons, underwriting summary
- the underwriter's recorded decision, case history, printable report, dashboard
- reading of the proposal forms printed in the tariffs
- optional language-model commentary, off by default
- optional language-model reading of prose, off by default, as proposals a person must accept
- retrieval over the tariff pages and a company's own documents, on the machine, with sources
- a company's hard limits as rules, each citing its clause
- an optional three-role language-model council, off by default, with masking and checked findings
- proposal forms saved as PDF, company documents in Word and PDF, case details
- the sixteen planned scenarios with hand-worked expected results (`tests/scenarios.py`)
- request limits, a cross-site check, and protective headers on every page

Still not allowed unless explicitly requested:

- embedding models or vector databases (retrieval is lexical and runs in the process)
- machine-learning classifiers
- autonomous agents
- automatic underwriting decisions
- claims prediction
- a database or cloud infrastructure

### 11. Derived data

The files in `master-files/` are the sources. Do not edit them from code.

Everything derived from them is rebuilt by `scripts/build_knowledge.py`: the converted tariffs under `knowledge/`, the rate schedules, the pincode zone list, and the add-on data. Do not edit derived files by hand. Change the source and rebuild. `tests/test_knowledge.py` compares the derived data with the sources.

### 12. Entered and derived values

A value a person enters is not a document fact. Record it as entered by the underwriter.

A value the code works out from other values, such as a zone from a pincode, is not a document fact either. Record it as derived, with what it was derived from.

When two sources disagree, do not choose one. Report the conflict and leave the value unset.

### 13. Company knowledge

A company's guidelines and treaties are confidential. Read them from a folder on the machine. Do not commit real company documents; `company-knowledge/` is ignored by git.

The documents under `underwriting/knowledge_base/sample/` are fictional. Keep them labelled as fictional wherever their content is shown.

Retrieval finds and cites clauses. It does not interpret them. A limit that must be applied exactly belongs in `company_rules.json` with the id of the clause that states it.

### 14. Pages

Pages are plain HTML and CSS from `underwriting/ui.py`. The content security policy allows no scripts; keep it that way.

Tests look for element ids and their text. When a status is shown as a badge, keep the class before the id, so that `id="...">VALUE</span>` stays together.

Read `UX_UI_REQUIREMENTS.md` before changing how a page looks. Every page goes through `ui.page()`. After a change, run the tests and `node scripts/audit_pages.js`. The pages are for desktop screens; phone layouts are not wanted.

### 15. Language-model steps

Every language-model step is off by default and optional. The rule-based workflow must work without any of them.

Before text is sent to a model, replace party names and contact details with placeholders. If a known name is still present, send nothing.

Check what a model returns before showing it. A value or finding must point to words in the material the model was given. Drop what cannot be checked.

A model's output never changes a fact, a rate, a premium, a referral reason, a status, or a decision.

### 16. Licence

The project is under the GNU Affero General Public License, version 3 only (`LICENSE`), so it can be built on only by open-source projects under the same licence.

- Add a library or copy code only if its licence is compatible with AGPL-3.0, such as MIT, BSD, Apache-2.0, LGPL or GPL-3.0. Do not add code under a proprietary, non-commercial or unknown licence.
- The files in `master-files/`, the data derived from them, and the `.cursor/` folder are not covered by the project's licence. Keep them under their own terms, and do not relabel them.
- Do not change the licence. That is the project owner's decision.

## Development philosophy

Build the smallest working version first.

Every future component should be capable of consuming structured underwriting data rather than depending directly on raw LLM output.
