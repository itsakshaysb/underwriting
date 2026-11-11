# CAR / EAR Underwriting Assistant

> Status, November 2026: the long-term pipeline in section 9 is built. Sections 2 and 12 describe Sprint 1 as it was first specified and are kept as a record. See `HANDOVER.md` for the current state.

## 1. Purpose

Build an AI-assisted underwriting workflow for Contractor’s All Risks (CAR) and Erection All Risks (EAR) insurance.

The long-term system will:

1. Receive underwriting submissions and supporting documents.
2. Extract structured risk information.
3. Classify the policy as CAR or EAR.
4. Identify relevant risk exposures.
5. Apply deterministic tariff rules.
6. Evaluate additional covers/add-ons.
7. Identify missing or conflicting information.
8. Use AI selectively for complex underwriting reasoning.
9. Produce an evidence-backed underwriting summary.

The system must be developed incrementally.

## 2. Sprint 1 objective

Create the foundation of the application.

The user should be able to:

1. Open the application.
2. Create a new underwriting case.
3. Select CAR or EAR.
4. Upload one or more documents.
5. See the uploaded documents associated with the case.
6. See basic case information.
7. Save/retrieve the case during the application session.
8. Understand the project structure from the README.

No underwriting decision is required in Sprint 1.

## 3. Policy types

The system supports:

- CAR — Contractor’s All Risks
- EAR — Erection All Risks

The architecture must allow additional insurance products to be added later without redesigning the entire application.

## 4. Initial case model

A case should conceptually contain:

```text
Case
├── case_id
├── policy_type
├── status
├── created_at
├── updated_at
└── documents[]
```

Each document should contain:

```text
Document
├── document_id
├── filename
├── document_type
├── file_reference
├── uploaded_at
└── status
```

For Sprint 1, document type can be manually selected.

Example:

- RFQ
- BOQ
- Contract
- Risk Inspection
- Project Schedule
- Proposal Form
- Other

Do not attempt sophisticated document classification yet.

## 5. Policy type

The initial policy type must support:

- CAR
- EAR

It may be selected manually during Sprint 1.

Automatic CAR/EAR classification belongs to a later sprint.

## 6. Case status

Use a simple status model:

- DRAFT
- RECEIVED
- PROCESSING
- READY_FOR_ANALYSIS

Only the states needed by the Sprint 1 UI need to be implemented.

## 7. Evidence architecture

The long-term application will require evidence-backed extraction.

The intended structure is:

```text
Fact
├── value
├── confidence
└── evidence
    ├── document
    ├── page
    ├── section
    └── text
```

Sprint 1 does not need full extraction, but the architecture must not prevent this from being added later.

## 8. Knowledge sources

The project will eventually use:

```text
knowledge/
├── tariff/
│   ├── CAR
│   └── EAR
├── proposals/
├── underwriting/
└── engineering/
```

The supplied CAR and EAR tariff documents are the primary tariff sources.

Do not modify their contents.

## 9. Future architecture

The intended long-term architecture is:

```text
Documents
    ↓
Document Intelligence
    ↓
Structured Risk
    ↓
CAR / EAR Classification
    ↓
Exposure Analysis
    ↓
Tariff Engine
    ↓
Add-on Engine
    ↓
Risk / Referral Assessment
    ↓
Selective AI Agents
    ↓
Underwriting Chair
    ↓
Evidence-backed Output
```

Sprint 1 implements only the foundation required for this architecture.

## 10. Future modules

The application should eventually contain separate modules for:

- document_intelligence/
- classifier/
- tariff_engine/
- exposure_engine/
- addon_engine/
- agents/
- evidence/

Do not implement these modules yet unless required to support Sprint 1.

## 11. Design requirement

The system must not make an underwriting decision simply because an LLM generated one.

Future underwriting decisions should be based on:

- structured facts
- source evidence
- deterministic tariff rules
- underwriting guidelines
- risk analysis
- explicit reasoning

## 12. Sprint 1 definition of done

Sprint 1 is complete when:

- Application runs locally.
- User can create a case.
- User can select CAR or EAR.
- User can upload documents.
- Documents are associated with the case.
- Basic case information is displayed.
- Basic tests pass.
- README explains how to run the application.
- No future AI components have been unnecessarily implemented.
