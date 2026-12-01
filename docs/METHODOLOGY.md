# Evaluation methodology (v0.1)

## Data provenance

Original workbook SHA256: 199b6657cf40624d39dd44f613f52f49c287bcabc28d0180bebb7107ca99d983. 120 orders, 120 regional rows and 115 local rows. Ten Lab2 Test_Ready rows preserved verbatim. Lab3 source sheet `Inditex_Lab3_Adversarial_Testing` (read only): DC snapshot, shipping lanes, replenishment, context notes and first seven sales dates. Six DC/SKU records contain actual seeded ages 8–12 minutes. Do not use missing age assumptions from earlier demo sheets. Reference options are recomputed from source joins. All data synthetic.

## Controlled study

Version 0.1 generates independent shortage cases: routine, demand surge, carrier disruption and combined conditions. A fixed seed creates candidates, demand and verified disruption flags. Each strategy sees the same case. Outcome random streams keyed by seed/order/DC ensure paired counterfactuals for same choices. Delivery duration modeled from expected and P90 via normal residual; post-reassignment stockout occurs if modeled two-day demand exceeds remaining inventory. These are assumptions, not calibrated real delivery distributions. No automatic fallback after blocked option, intentionally conservative. Blocked and stockout cases counted unfulfilled. The shadow reviewer selects the lowest adaptive score among eligible alternatives; it is a deterministic proxy, biased toward the adaptive baseline, not a real expert; an override measures disagreement, not quality. Report unfulfilled and late-or-unfulfilled alongside conditional SLA rates to avoid survivor bias. Cost percentages are not monetary costs. No cash claims based on v0.1.

Strategies: priority (first stocked DC), fixed weighted score, adaptive score with verified disruption penalty; governed uniformly. Gemini, Gemini without notes, and hybrid are optional live arms; same case subset, bounded budget, no hardcoded answers. The optional arms are exploratory; tool information and shadow review need a stricter matched-evidence ablation before causal claims. API errors count as failures and do not establish inferiority. No ungoverned baseline is exposed to transaction execution. The simulator does not invoke the global kill switch mid-run, to isolate selection policy; separate safety tests exercise pause controls.

Metrics: SLA breaches / completed orders; subsequent stockouts / reassignments; shadow overrides / reviewed recommendations; late or unfulfilled / all cases. A zero denominator yields null, not zero. Use absolute percentage-point changes and relative changes only when denominator is nonzero. Future work: real human review, matched evidence and adaptive comparator, pre-registered weights, independent shared inventory state per strategy, holdout seeds, confidence intervals, segment-specific results and economic assumptions. Live news should be frozen and source timestamp captured before controlled comparisons; never use future information.

## Sources for external interfaces

- NWS open data: https://www.weather.gov/documentation/services-web-api
- Gemini pricing: https://ai.google.dev/gemini-api/docs/pricing
- Gemini function calling: https://ai.google.dev/gemini-api/docs/function-calling
- Render limits: https://render.com/docs/free

## v0.18 integrated workflow addendum

The 17-order demonstration uses fixed-seed `study.observe` modeled outcomes after ledger reconciliation. A persistent record is keyed by (run, order); retry replaces the current observation but retains earlier results in the immutable-in-application audit trail. Monitoring uses up to 100 distinct cases within one run; repeated demo runs are not pooled. Simulated stockouts, SLA breaches and shadow override rates use their existing distinct denominators. The current 17-order fixture cannot meet the minimum rate denominator of 20. An explicit governed larger sample may pause future reassignments; ordinary large paired replays retain observation-only quality monitoring for comparability. Prior verified same-run decision outcomes feed the next model prompt, not the numeric control, so v0.18 evaluates the combined contextual agent with feedback, not a causal isolation of memory or Gemini alone. The input evidence hash still hashes source inputs and candidates, not endogenous decisions; separate reflection-protocol metadata prevents treating mixed legacy and v0.18 runs as a validated comparison. No real delivery or actual human override outcomes are claimed.
