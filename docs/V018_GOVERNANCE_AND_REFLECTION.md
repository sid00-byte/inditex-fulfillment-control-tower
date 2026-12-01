# v0.18 — Governance and reflection operating guide

## Scope and course alignment

This release preserves v0.17's fixed 17-order cohort, numeric baseline, contextual Gemini tools, independent gate, transaction ledger, comparison, manual safety test and failed-order retry. It adds only the safety/feedback functionality identified in the course alignment review. All datasets are synthetic; no production systems are connected.

Course basis: IE-GY 9113B Week 8 SPAR study note (Reflect feeds Sense; Memory is more than a log), Week 9 Lab 3 study note sections 4.3–4.4 (circuit breaker, kill switch, trusted inputs, human escalation and stopping rule), Week 12 Lab 4 governance slides (readiness, stop/rollback signal and owner). These principles guide the implementation; the numerical thresholds below are project design choices, not thresholds prescribed by the professor or Inditex.

## 1. Independent failure circuit

| Condition | Trigger | Reset while planning |
|---|---|---|
| Transient network/HTTP failure | 15 consecutive attempts | Successful HTTP response |
| Final-submission validation failure | 5 consecutive rejected submissions | Non-rejection turn; valid submission completes plan |
| Stalled tool loop | 8 consecutive turns with no new returned tool evidence or valid submission | New tool evidence |
| Terminal model-order failure | 3 consecutive terminal errors across decision cases in a run/retry | A valid completed plan, including abstention |

The circuit is scoped to the integrated workflow and failed-order retry. An open circuit logs `CIRCUIT_OPEN`, moves autonomy to PAUSED and rejects further model processing in that run. Remaining affected decision cases are labeled API_SKIPPED and route to human review. Routine valid RPA confirmations can continue. No algorithm fallback is called Gemini. Earlier transactions are not reversed automatically. The successful-call count and total useful turns remain unrestricted; provider quotas and context limits still apply. The original free-tier opt-in remains.

Pause is checked before and after model responses and between retries. A pause followed by recovery cannot authorize a stale in-flight model plan: the control epoch is checked again under the transaction gate. A blocked socket with no timeout cannot be interrupted by Python's synchronous HTTP client; a provider Retry-After sleep may also delay loop cancellation. Stop the local server if necessary, then inspect the audit. The independent transaction gate is not bypassed. Legacy read-only research helper endpoints are retained outside this workflow-scoped circuit.

## 2. Reflect → Sense

After each result commits, the existing independent ledger check verifies action, DC, quantity, event ID and authorization. A new `reflection_v018` table stores one current observation per run and order. `AUTOMATIC_REFLECT` audit events retain the history, including superseded observations. The next model prompt carries up to five prior ledger-verified decision cases from the same run (action, selected DC, gate failure labels, simulated outcome). This is explicit episodic feedback; no autonomous model training or policy updates are claimed. No previous case can authorize the current order, supply its evidence IDs, or overwrite current verified facts. No manual reference answer or result from the other experimental arm is included. On retry, previously recorded other cases in that run may inform the retried case; the old observation for the current case is excluded. Legacy runs have no retroactive memory entries.

The modeled outcome is generated using the same seed and observation function as the existing comparison. A verified ledger is an actual sandbox fact; delivery time, stockout and shadow review are synthetic observations, not verified real-world outcomes. If reconciliation fails, its record is excluded from model memory.

## 3. Automatic quality monitor

After every newly recorded order, compute counters over the most recent 100 distinct order records in the current run. A retry replaces its observation, rather than inflating the denominator. Separate runs of the same fixture never count as additional independent evidence.

| Signal | Existing trigger | Response |
|---|---|---|
| Critical control violation | Any | Immediate global pause via ledger reconciliation |
| Stockouts / reassignments | >2%, at least 20 reassignments | Pause |
| SLA breaches / completed | >5%, at least 20 completed | Pause |
| Shadow overrides / reviewed proposals | >15%, at least 20 reviewed | Pause |
| Reassignment volume / processed orders | >25%, at least 20 orders | Warning only |

Default operational 17-order run enforces the quality gates in either mode. It is deliberately too small for the percentage triggers, so do not claim that the 17-order run demonstrates a rate-triggered pause. The original manual synthetic safety test remains in Reflect. For an automatic threshold demonstration using more independent synthetic cases, use the existing API with an explicit governed mode; the legacy larger comparison replays remain observation-only for rate triggers. With the fixed seed, the adaptive 50-case governed replay triggers STOCKOUT_RATE and OVERRIDE_RATE, then prevents further reassignments. It is not a production-risk estimate. This API exercise replaces the latest 50-case result, not the 17-order columns.

```bash
curl -s http://127.0.0.1:8000/api/run \
  -H 'Content-Type: application/json' \
  -d '{"strategy":"adaptive","n":50,"governed_monitor":true}' > governed-50.json
```

If the sandbox is token-protected, provide the configured operator header locally. Restore autonomy through PAUSED → RECOVERY → ACTIVE only after inspecting evidence and documenting remediation; the sandbox records operator reasons, not independently authenticated enterprise roles or a formal test-gated recovery. The existing state transition procedure remains unchanged.

## 4. Presentation and comparison

1. Upgrade without resetting; old saved runs are retained.
2. Run OFF then ON in v0.18 on the same 17-order fixture. The original inputs and candidate evidence are byte-for-byte unchanged.
3. In Plan, open Reflect → Sense feedback. In Reflect, open rolling quality / feedback evidence. Export run and comparison JSON; audit includes circuit/monitor details.
4. If a failure trips the circuit, inspect the reason, fix the issue, document recovery, and use the existing retry control for API_ERROR / API_SKIPPED orders when ACTIVE. Already successful orders remain intact. A run that had a pause remains provisional even after retry; rerun both modes for a clean comparison. A mixed legacy/v0.18 protocol comparison is also provisional.
5. For the course, demonstrate the manual safety test or the governed 50-case exercise separately, then restore control before the final 17-order comparison.

Remaining limitations: no live delivery feed, no enterprise RBAC, no autonomous policy learning, no shared global inventory model, no full browser or live Gemini validation in authoring, no PostgreSQL integration test. This is a course prototype rather than a production system.
