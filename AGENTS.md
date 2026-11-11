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

Still not allowed unless explicitly requested:

- RAG, embeddings, vector databases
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

## Development philosophy

Build the smallest working version first.

Every future component should be capable of consuming structured underwriting data rather than depending directly on raw LLM output.
