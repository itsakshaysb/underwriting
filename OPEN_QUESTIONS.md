# Open questions

Everything here is waiting on the project owner. For each one the list gives the question, what the application does today, and what an answer would change. Nothing on this list was guessed: where a default is in place it is the cautious one, and the result says so.

Last updated: 23 November 2026.

## A. Tariff readings

These are places where the tariff or the workbook does not say outright how a figure should be taken.

### A1. Earthquake premium for a project longer than 12 months

- **Today:** not calculated. The line is left for the underwriter. The EAR tariff says the rate "should be reworked" beyond 12 months and gives no formula; the CAR tariff states pro-rata only for a period shorter than one year.
- **Why it matters:** most projects run longer than 12 months, so their earthquake line is blank.
- **If the answer is "charge pro-rata for the whole period":** an 18-month project is charged 1.5 times the annual rate.
- **To apply:** in `underwriting/tariff_engine/rules/car.json` and `ear.json`, change `"beyond_full_period": "REVIEW"` to `"PRO_RATA"` on the earthquake rule. It is already built and tested.

### A2. A testing period written in days

- **Today:** 28 days or fewer counts as the first testing month. Anything longer in days, including "30 days", is flagged, and the underwriter enters the months.
- **If the answer is "30 days is one month":** every started 30 days counts as a month. 30 days is 1 month, 45 days is 2.
- **To apply:** in `ear.json`, on `ear_basic_rate_schedule`, change `"testing_days_per_month": null` to `30`. Already built and tested.

### A3. The unit of the workbook's earthquake rates

- **Today:** the table (0.5, 0.25, 0.1, 0.05) states no unit and is read as per mille per year, the unit of the tariff's earthquake clause.
- **If that is wrong:** every earthquake premium changes. Say what the unit is.

### A4. The workbook earthquake rates for CAR as well as EAR

- **Today:** the workbook table is used for both. The CAR tariff's own clause wrote its rate three ways (%o, percent, per mille), so before this it was not calculated at all.
- **Confirm** the workbook table applies to CAR.

### A5. EAR testing months beyond the first

- **Today:** each testing month after the first is charged at column 7 of the rate schedule, in addition to the normal monthly rate for that month. This follows the column heading, "for testing period extension within policy period".
- **If the testing rate is instead of the normal monthly rate:** the basic rate is a little lower for cases with more than one month of testing.

### A6. The sum insured on the CAR proposal form

- **Today:** `TOTAL VALUE OF CONSTRUCTION`, under the form's sum insured heading, is taken as the sum insured.

### A7. The sum insured on the EAR proposal form

- **Today:** the `Completely Erected value` is taken as the sum insured for rating, because it is the total of the items General Regulation 5 lists. The form's `TOTAL SUM INSURED` also includes the limits for debris removal, third-party liability and other covers, which are rated on their own, so using it would charge them twice.

### A8. A policy period written in days

- **Today:** flagged. Periods are counted in whole months.

### A9. Higher-excess discount

- **Today:** the discount is taken off the lines charged at the basic rate (basic premium, escalation, debris removal, third-party liability, surrounding property). It is not taken off the earthquake premium. The tariff allows a separate discount on the earthquake premium for a higher earthquake excess, which is not built.
- **Today:** an excess of one times the minimum earns no discount.

### A10. Provisional rates in the rate schedule

- **Today:** a row the tariff marks as provisional (for example "All other risks not covered above") is rated, with a warning that the tariff refers the final rate to the Committee, and a referral reason.

### A12. Earthquake cover left out in Zones III and IV

- **Today:** the tariff makes earthquake cover optional in Zones I and II, and a case that leaves it out there is charged no earthquake premium. The tariff charged nil in Zones III and IV, so it says nothing about leaving the cover out there. Under the workbook rates those zones are now charged. A case that leaves the cover out in Zone III or IV is rated as before, with a warning.
- **Confirm** whether earthquake cover is optional in Zones III and IV.

### A13. The CAR earthquake excess discount in Zones III and IV

- **Today:** the CAR clause grants the discount on the earthquake premium "for risks located in Earthquake Zones I and II". A CAR case in Zone III or IV with a higher earthquake excess is flagged for review. The EAR clause has no such limit and is applied in every zone.
- **Confirm** whether the CAR discount applies in Zones III and IV now that they are charged.

### A14. The catalyst excess minimum

- **Today:** the EAR tariff prints the minimum as "Rs. 2,50.000/-", which is read as Rs 2,50,000.

### A11. Rates the tariff states without saying what they apply to

- **Today:** not calculated. They are: storage at the fabricator's premises, maintenance visits and extended maintenance cover, rates for extension beyond the policy period, dismantling, testing of second-hand machinery, the open-cycle mode of gas turbines, and trial operation of thermal plants beyond 72 hours.
- **Needed:** for each, the amount the rate is applied to (the sum insured, the value of the item, or something else).

## B. Data to correct in `master-files/`

After any change, run `python3 scripts/build_knowledge.py` and then the tests.

### B1. The pincode sheet

- 6 rows could not be used. They are listed in `knowledge/eq_zone/bad_rows.csv` with the reason.
- 121 pincodes appear with more than one earthquake zone. The application gives no zone for these until the sheet is corrected.

### B2. The add-on reference sheets

- The agreed and not agreed positions change. The sheets are the place to change them.
- They are used as reference only: the summary shows the usual position beside each requested cover and raises a referral reason for "not agreed". They decide nothing.

## C. Decisions

### C1. Use of a language model

**Answered on 12 November 2026.** The ideal is a model hosted on the company's own server, so that nothing confidential leaves it. For this project, which is a demonstration, a commercial model is used through its API.

Three optional steps exist. All are off until switched on, and none has been run against the live API: they are tested with stand-in replies. An API key is needed to see them work.

| Step | What leaves the machine | Switch |
| --- | --- | --- |
| Commentary on a finished summary | Statuses, premium lines, referral reasons. No names, no document text. | `UNDERWRITING_LLM=anthropic` |
| Reading values written in prose | The text of the case's documents, with contact details and known party names replaced by placeholders. | `UNDERWRITING_LLM_EXTRACTION=anthropic` |
| The council | Case details, the text of inspection and engineering reports, and the retrieved company clauses, with names and contact details replaced by placeholders. | `UNDERWRITING_LLM_COUNCIL=anthropic` |

- **Still open:** a first run against the live API, and for real use, a model on the company's server. The call is made in one place, `underwriting/agents/claude_client.py`.

### C2. The words for the underwriter's decision

- **Today:** `PROCEED_TO_QUOTE`, `REFER_TO_HIGHER_AUTHORITY`, `AWAITING_INFORMATION`, `DECLINE`.
- **Confirm or replace** with the words your team uses.

### C3. Underwriting guidelines and authority limits

- None has been supplied. Referral reasons come only from recorded states (a conflict, a missing fact, an unread document) and from tariff clauses.
- **If you have** guidelines, an authority matrix, or a risk appetite statement, they can be added as rules with their source.

### C4. Real submissions

- Document reading has been measured only on fictional submissions written for the test (`tests/realistic.py`).
- **Needed:** two or three real submissions with the names removed, to see how the reader does in practice.

### C5. Retrieval, the council, and machine learning

**Retrieval and the council were asked for on 12 November 2026 and are built.** The reason given: every insurer has its own guidelines and reinsurance treaties, which are confidential and stay on its server.

- **Retrieval** searches the tariff pages and a company's own documents on the machine. It is lexical (BM25): it finds a clause by shared words, not by meaning.
  - **Open:** whether to add meaning-based search with an embedding model. That needs a model download and more memory, and would run on the same machine.
- **Company documents** are a fictional sample for now, in `underwriting/knowledge_base/sample/`. Every limit in it is invented.
  - **Needed for real use:** the company's own guidelines, authority matrix, and treaty terms, placed in a folder outside the repository.
- **The council** has three roles: engineering analyst, guidelines and treaty analyst, chair. Completeness, tariff, and coverage stay with the rules, which work them out exactly.
  - **Confirm** three roles is right, or say which other role the demonstration needs.
- **Machine learning** is not built. There are no past cases with outcomes to learn from. A model trained on made-up cases would only learn the rules used to make them up.

### C6. A working tool or a demonstration

**Answered on 12 November 2026:** a demonstration project for the owner's CV. `python3 scripts/seed_demo.py` fills it with five fictional cases.

## D. Not built

- Reading scanned documents. OCR is not used. A proposal form saved as PDF is read only when its text keeps its columns.
- Earthquake first-loss cover.
- Meaning-based (embedding) search, and machine-learning classifiers. See C5.
- Sign-in, more than one user, or a database. Cases are saved in one file.
- A per-case change to an add-on reference position.
- Dismantling, second-hand testing, open-cycle gas turbine, and extended test runs. The tariff states a rate without the amount it applies to (A11).
