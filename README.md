# Inditex Fulfillment Control Tower — v0.18 unified 17-order demonstration

NYU IE-GY 9113B academic sandbox. Fictional operational data, no affiliation with Inditex. **No live production transactions.** A separate clean codebase; no Google Sheet is modified and no subway project resources are used.

## Current release — v0.18

Preserves v0.17 and the same 17-order data fixture. Adds a failure-based circuit breaker, verified Reflect → Sense feedback, and automatic simulated quality monitoring. See [v0.18 governance and operating guide](docs/V018_GOVERNANCE_AND_REFLECTION.md). Historical release notes below describe earlier behavior and are superseded by this release where they differ.

## New in v0.13 — unified workflow

The original ten orders and seven seeded contextual fulfillment exceptions are processed in one 17-order queue (fixture `demo_17_v016`). Every order enters the existing RPA validation, decision routing, independent authorization, sandbox transaction or human review, and audit workflow. The separate v0.12 contextual panel is removed. The new orders have raw reports and trusted synthetic verification records; Gemini extracts context and selects read-only lookups, then a deterministic solver ranks options. The numeric arm uses the initial ERP snapshot. Both arms authorize against the same independent verified snapshot. The manually structured reference is available inside the individual order's planning evidence, not as a separate run or model result. See [the integrated scenario guide](docs/CONTEXTUAL_CHALLENGE.md).

## Quick start (free, macOS/Linux)

Extract ZIP, open Terminal in the project directory, then:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. The entire application is one page; there is no navigation or technical-tools menu. Switch Gemini off (adaptive algorithm) or on (live model), then **Run 17 orders**. The animated workflow uses actual backend progress events and committed order results. Replay uses the saved results without API calls or transactions. Click a workflow stage to see its records, including candidates, authorization checks and tool traces when present. Human review actions are under the escalation stages, and safety test/audit controls are under Reflect; pause/recovery remains in the header, followed by the unified value table. Public search is disabled for this demonstration. Running again creates a fresh sandbox run rather than changing the original source records.

### Optional PostgreSQL

Local SQLite is the zero-install fallback used for the verified tests. Docker Compose starts PostgreSQL 16 and the same FastAPI app:

```bash
docker compose up --build
```

This PostgreSQL profile is supplied but was not run in the authoring environment. Schema is initialized through SQLAlchemy metadata, not Alembic migrations yet. The UI uses dependency-free HTML/CSS/JS rather than React to avoid an unnecessary Node build. The API and SQLAlchemy modules are separate.

### Optional live Gemini — strictly free-tier only

Create a Google AI Studio API key in a **non-billed project**. Confirm the model's free quota and tool-calling support at https://ai.google.dev/gemini-api/docs/pricing. Never put the key in source code, browser JS, Git or chat. Export variables in your shell before starting:

```bash
export GEMINI_API_KEY='YOUR_LOCAL_KEY'
export GEMINI_MODEL='YOUR_CONFIRMED_FREE_TIER_MODEL_ID'
export GEMINI_FREE_TIER_CONFIRMED=yes
```

Enable Gemini, then run. There is no application-imposed daily request cap; the old GEMINI_DAILY_CALL_LIMIT variable is ignored. Request attempts are recorded for audit only. Provider-side quotas still apply. There is no application-imposed model-turn or tool-call ceiling. Tool schemas and independent authorization remain enforced. Keep billing disabled; the application cannot guarantee free usage on a billed project. Temporary API errors retry with backoff until recovery or a failure-based circuit breaker trips. A permanent error escalates the affected order; three consecutive terminal model-order failures pause autonomy. No request timeout or total successful-call cap is imposed. No fake fallback labeled Gemini. The browser interface does not expose external search; optional backend tools remain in the codebase. NWS public alerts need no paid key; they are coarse state-level evidence and any live external investigation requires human validation before reassignment. Optional Google Search grounding requires a separately verified free quota (`GEMINI_SEARCH_FREE_CONFIRMED=yes`); otherwise public-news tool returns NWS evidence, not general news. Do not enable grounding on a billed project. No outbound calls were performed in authoring tests. See `docs/METHODOLOGY.md`.

### Hosting (optional)

`render.yaml` specifies a free web instance and requires an explicitly supplied `DATABASE_URL`. Use a **new** private repository named `inditex-fulfillment-control-tower`, dedicated free PostgreSQL database, new service and dedicated credentials. Do not reuse the subway workspace's free quota if it would affect that service; Render free hours are shared per workspace. Avoid payment-method enrollment and overages. The free database expires after 30 days, and free instance storage is ephemeral; retain local backup. Verify all free-tier limits before provisioning. Set `DEMO_TOKEN` to a strong random value. Hosted API requires the token; this is a single-operator demonstration, not enterprise RBAC. Do not expose the local unauthenticated mode beyond localhost. No repository or cloud deployment has been created.

## Upgrade from v0.6 or earlier (preserve your database)

Stop the server with Control+C. In the same Terminal session, extract the new ZIP over the existing folder:

```bash
cd ~/Downloads
unzip -o Inditex_Fulfillment_Control_Tower_v0.18.zip
cd inditex-control-tower
bash start_local.sh
```

The archive contains no database, secrets, virtual environment or cache files. No reset is required. To start with a clean demonstration only, stop the server and optionally run `python3 reset_db.py` before starting; it archives prior evidence and retains the local API request counters.

### Comparison (v0.13)
The single-page workflow processes 17 fixed synthetic orders. Turn Gemini OFF and run, then ON and run again. The order-by-order section updates from committed streaming results as each order completes. The prior completed run for the other mode remains visible; a rerun replaces the selected mode rather than accumulating cases. Seven stock shortages and two verified operational exceptions with sufficient local inventory reach the decision layer; the other eight use deterministic routing. Only live Gemini results can establish a model-related advantage. An API failure or incompatible evidence/control state is marked unavailable, not scored as an AI benefit. The aggregate table shows observed differences even when validation fails; the eligibility label and exact reasons distinguish provisional comparisons. Export includes the individual decisions, evidence, and classifications. Reset archives all old records and clears both columns.

The historical fixture `demo_10_v011` preserves the original ten order IDs and the 3-pass/5-integrity-failure/2-shortage split. It does not alter `lab3.json` or the v0.5 fixture file. The v0.11 case data are in `data/lab3_context_demo.json`: ORD-0011 CT-04 capacity changes from 91% to 78%, expected delivery from 4.7 to 3.2 days and P90 from 5.8 to 3.8 days; NY-02 remains at P90 4.4 days and incremental cost 10%. CT-04 costs 17%, and has lower stock cover. Both satisfy hard governance. The synthetic customer preference is P90 ≤4 days within a 20% incremental cost allowance. The existing numeric adaptive baseline selects NY-02; live Gemini may choose CT-04 after interpreting the notes, or may not. A deterministic rule using that same preference could also select CT-04: this illustrates the benefit of interpreting contextual reports over the current numeric-only baseline, not inherent AI superiority. ORD-0045 retains its infeasible alternatives: abstention is a recommendation-quality benefit, not a delivered order. All outcome rates are simulated; the original fixture has two shortage cases; the current unified fixture has seven shortages and two additional operational exceptions. This is a teaching demonstration, not production evidence. Legacy backend research endpoints are retained but not exposed in the web interface. Google provider quotas still apply.


### v0.13 validation
78 Python tests passed, including integrated stream, transaction, audit, paired evidence, simulated model-tool and governance tests. Node UI checks passed. No live Gemini call or full browser test was performed for this version. All contextual reports are fictional; the seeded demand used by the existing outcome simulator is derived from initial available stock and stock cover. Outcomes are illustrative, not actual delivery data. Legacy ten-order and read-only challenge endpoints remain for backward compatibility but are not exposed in the current interface.

### v0.14 transport resilience patch
Default socket timeout is 90 seconds (override `GEMINI_TIMEOUT_SECONDS`, range 25–180). Temporary timeouts and HTTP 408/500/502/503/504 escalate only the affected order; other orders continue. Configuration and quota errors still suspend remaining live calls. No automatic retries or extra model calls are introduced. NDJSON heartbeat every ten seconds during idle streaming. The full 17-order workflow, model tool limits and independent gate remain unchanged. Live provider latency and quota were not verified.

## New in v0.15 — unrestricted live Gemini workflow

The active 17-order workflow has no application-imposed Gemini socket timeout, request count, tool-turn count, tool-call count, or output-token ceiling. Legacy `GEMINI_TIMEOUT_SECONDS` and `GEMINI_DAILY_CALL_LIMIT` are ignored. Each outbound attempt is audited. HTTP 408/429/500/502/503/504 and temporary transport failures retry indefinitely with exponential backoff (respecting numeric Retry-After), without switching to an algorithm result. Permanent configuration, permission, TLS and malformed-response errors still surface on the affected order, and no subsequent order is skipped. Google quotas, context windows, safety filters and upstream connection limits remain outside this app's control. A hard quota can leave the workflow waiting indefinitely; monitor terminal logs and stop the local server with Ctrl+C (or terminate the process if necessary). Retrying can consume quota or incur charges in a billed project. The existing explicit free-tier confirmation and optional search consent are retained. The independent governance engine and unified fixture are unchanged. Live provider access was not exercised during testing.

## New in v0.16 — diversified orders and operational exception routing

The seven synthetic cases now use five SKUs, three assigned DCs, varied quantities, and consistent per-order alternative inventory. CTX-02 (5 ordered / 7 local) and CTX-03 (4 ordered / 6 local) demonstrate sufficient stock but a verified local packing outage or carrier suspension. A trusted seeded intake flag `Operational_Review_Required` routes these orders to the same decision stage as shortages; unverified free text alone does not set this flag. Integrity failures still take precedence, and independent authorization still controls every reassignment. Both OFF and ON see identical inputs and the same verified candidate snapshot. The original ten orders and unrestricted v0.15 Gemini transport are unchanged. The new cohort identifier prevents comparisons with old saved runs. No live Gemini or full browser validation is claimed.

## New in v0.17 — model validation recovery and transparent comparisons

- Existing v0.16 SQLite database and evidence fixture (`demo_17_v016`) are compatible. Stop the old server and extract over its existing directory. Do not reset the database if preserving the saved runs. No database is bundled.
- Invalid final context or recommendation fields receive precise tool-response validation feedback; Gemini must submit a corrected response. Evidence IDs must exactly match an available source. Rejected submissions retain structural diagnostics (field types and validation errors), not arbitrary rejected raw text; validated tool traces remain available. Unknown tools, unsupported protocols, and permanent provider errors still fail closed. There is no application-imposed correction-attempt ceiling or Gemini socket timeout. Persistent invalid outputs can therefore delay completion; provider quotas remain in force.
- The aggregate table shows provisional differences when comparison eligibility fails, with reasons and failed order IDs. Matched decision analysis excludes unavailable cases in both arms and reports its denominator; it is not an end-to-end reliability metric. Rates with different denominators remain descriptive.
- **Retry failed Gemini orders** reprocesses only unresolved model failures in the completed current-fixture Gemini run. The retry uses the original order and candidate evidence, checks current ACTIVE autonomy and the independent gate, refuses already-reviewed orders and duplicate transactions, and retains prior result and superseded review in the audit history. Prior failures and validation rejections remain counted even if recovered. Already successful decisions are unchanged. A manually reviewed failed case requires a fresh run rather than overwriting a human decision. If the server process is killed during a retry, inspect audit records and start a fresh run; interrupted retry status is not automatically resumed.
- Comparison is a seeded academic demonstration, not production uplift. No live model call or browser end-to-end test was performed for this patch; test doubles and the supplied comparison export were used.

## New in v0.18 — course-aligned safety and reflection

- The existing integrated workflow has a per-decision circuit: 15 consecutive transient transport failures, 5 consecutive invalid submissions, or 8 consecutive model turns without new tool evidence or a valid submission. Three consecutive terminal model-order failures also open the circuit. Valid progress resets the relevant counters. Subsequent model cases are marked skipped and sent to human review, not replaced with algorithm results.
- No application-imposed Gemini socket timeout, overall API-call budget, output-token ceiling, or fixed total turn limit. The new counters measure consecutive failure, not successful progress. A hung in-flight request cannot be forcibly interrupted without a transport timeout; pause takes effect at the next safe boundary and the transaction gate remains independent.
- Each completed order gets a persisted reflection record after independent ledger reconciliation. The most recent five verified prior decision cases from the same run feed the next Gemini prompt. Prior-case facts and fixed-seed simulated outcomes are labeled and never authorize stock changes or change hard policy. No cross-arm memory or human reference answers enter model prompts.
- Automatic quality monitoring runs after every recorded order, using up to 100 distinct cases within that run. The existing 20-observation minimum and rate thresholds remain. The 17-order cohort cannot activate the percentage-based triggers by itself. Critical integrity failures and the failure circuit can pause immediately. A larger governed synthetic run is available using the existing API: `POST /api/run` with `{"strategy":"adaptive","n":50,"governed_monitor":true}`. Ordinary larger comparison replays are observation-only for simulated quality rates, preserving their paired design.
- The existing Reflect stage displays ledger verification, modeled outcome, denominators, triggers and feedback. The existing Plan evidence shows memory. No extra demonstration panel. Legacy database records remain readable; the new table is created automatically. Mixed legacy/new comparison protocols are provisional; run both modes fresh for final evidence.
- 112 backend tests passed (101 preserved + 11 new), plus JavaScript syntax and UI fixture checks. The live Gemini service, PostgreSQL and full browser rendering were not independently tested. The optional legacy read-only research helpers are not the operational workflow; the new failure circuit is scoped to integrated planning and retries.
