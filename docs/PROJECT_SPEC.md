# Locked requirements and acceptance gates

## Objective

Determine whether Gemini's contextual, tool-using judgment adds incremental value to conventional algorithms under equal evidence and independent authorization. No presumption that Gemini wins. Cash, Customer, Operations are separate threads; monetization must be explicitly assumption-based.

## Forum 3 design

RPA six checks: existence, mapping, sufficient verified quantity, freshness, status, duplicate event. All pass confirm; insufficient stock enters alternative generation; other data integrity failures escalate. v0.16 extends the intake with an optional trusted operational-clearance check: an otherwise valid order with a verified local operational exception also enters alternative generation, even when sufficient stock exists. Original six-check Lab 2 behavior is unchanged. Candidate selection and authorization remain separate. Unknown numeric evidence fails closed. Gemini never writes inventory or modifies policy. Rejected top recommendation escalates; no silent retry of a lower choice. WAIT requires human review. Atomic stock decrement + assignment record + audit; unique event within a run. Case snapshots from historical data are evaluated at their original logical time, not presented as live records.

## Lab 4 and Week 13

Stabilise (trusted backbone) → Automate (validated deterministic rules) → Orchestrate (bounded governed agent). Gate readiness, stop signals, CoE owner. Inventory Control owns exceptions; board sets objectives and risk tolerance; CoE owns pause and recovery. Gate individual transactions, monitor quality and system-level control integrity. Human accountability never delegated. Keep original Make/Sheets artifacts as evidence.

## Implementation state

- Verified locally: source recovery, 10 order regression, candidate joins, deterministic selectors, fail-closed authorization, transaction rollback, replay idempotency, pause/recovery, simulated outcomes, local API and UI assets.
- Implemented but unverified live: bounded Gemini function calling, NWS and optional search grounding, Docker/PostgreSQL profile, Render config.
- Pending: full continuous state simulation, real model runs under matched conditions, live outcome-driven Reflect, persistent memory, actual override execution workflow, role separation, financial model, statistical comparisons, cloud deployment and board evidence.
