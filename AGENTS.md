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

### 10. Sprint 1 scope

Sprint 1 is only the project foundation.

Sprint 1 includes:

- project structure
- basic application
- document upload
- case creation
- CAR/EAR selection
- basic document metadata
- basic data model
- initial tests
- README

Sprint 1 does NOT include:

- RAG
- embeddings
- vector databases
- tariff calculation
- add-on engine
- machine-learning classifier
- LLM agents
- underwriting council
- claims prediction
- automatic underwriting decisions

Do not implement these features during Sprint 1.

## Development philosophy

Build the smallest working version first.

Every future component should be capable of consuming structured underwriting data rather than depending directly on raw LLM output.
