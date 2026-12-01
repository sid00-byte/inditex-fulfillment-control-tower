# v0.16 — Contextual cases in the unified fulfillment workflow

All seven cases are fictional seeded operational examples, not real Inditex records. They are appended to the original ten orders in the same run. Original workbooks and Lab 2 inputs are unchanged. The new cohort has three RPA confirmations, five direct integrity exceptions and nine decision cases (seven stock shortages, two verified operational exceptions with sufficient stock).

## Run and inspect

Start the application as described in README. Run all 17 orders with Gemini OFF, then ON with a locally configured confirmed free-tier model. Click the decision stage to inspect operational reports, authoritative candidate records, planning snapshots, manual references and Gemini tool records. The original comparison and order-by-order tables cover all 17 orders; replay and export use the same committed results. There is no separate contextual lab in the UI.

| Order | Contextual exception | Numeric outcome (verified offline) | Manually structured reference (not model result) |
|---|---|---|---|
| CTX-01 | Customer support preference | NY-02 | CT-04 |
| CTX-02 | Warehouse incident | Review (capacity) | CT-04 |
| CTX-03 | Carrier alert | Review (SLA) | CT-04 |
| CTX-04 | Conflicting inventory reports | Review (unknown stock) | Review |
| CTX-05 | Incomplete packaging information | NY-02 | CT-04 |
| CTX-06 | Combined exceptions | Review (capacity and approval) | PA-03 |
| CTX-07 | Evidence-linked audit | CT-04 | CT-04 |

The numeric planner sees the initial ERP snapshot. Gemini receives raw reports and initial candidates, selects bounded read-only tools and submits typed soft context. A shared deterministic solver ranks feasible candidates using that context and retrieved records. Both modes commit only through the existing independent authorization function against authoritative records, including verified extra approval where applicable. Missing or conflicting stock remains unknown and blocks authorization. The final candidate displayed in the result is the authoritative snapshot; the originally proposed planning snapshot is retained separately. No model response can modify stock, policy or approval. The manual reference does not enter model prompts or execute transactions. Preference alignment is assessed against the seeded reference independently of the model. No actual delivery or labor savings are measured. Simulated demand for new cases is derived from the seeded initial stock and cover; stock reservations are independent per order and run, as in the existing academic sandbox.

The baseline illustrates the cost of incomplete structured inputs, not a fundamental limit of conventional software: a rules-based parser or integration with the same verified inputs may perform equally well. Live model performance is unverified. No fabricated results are provided. The prior read-only API remains for compatibility only.

## Diversified synthetic intake (v0.16)

| Order | SKU | Assigned DC | Requested | Local stock | Trigger |
|---|---|---|---:|---:|---|
| CTX-01 | SKU-1003 | NJ-01 | 3 | 1 | Shortage |
| CTX-02 | SKU-1004 | PA-03 | 5 | 7 | Verified packing outage |
| CTX-03 | SKU-1002 | NJ-01 | 4 | 6 | Verified carrier suspension |
| CTX-04 | SKU-1001 | CT-04 | 6 | 2 | Shortage |
| CTX-05 | SKU-1005 | PA-03 | 4 | 0 | Shortage |
| CTX-06 | SKU-1004 | NJ-01 | 8 | 3 | Shortage |
| CTX-07 | SKU-1002 | PA-03 | 3 | 1 | Shortage |

`data/context_challenge_v016.json` contains the new fixture; the v0.12 fixture remains as historical evidence. The operational clearance check is a deterministic routing signal supplied by trusted synthetic intake, not a Gemini conclusion. A production deployment would need a verified operational event feed to supply the flag. Raw reports remain untrusted and no model tool can modify it. Both modes see the same structured flag and are subject to the same authorization. Assigned local DCs are not alternative candidates; orders routed for operational review cannot automatically confirm against the blocked local DC. A valid alternate must cover the entire order, not merely the shortage. Every transaction remains isolated to its order/run; shared inventory contention is not simulated.
