# Phase 6A — Trusted behavioural features and point-in-time local replay

## Executive summary

Implemented a **shadow-only**, versioned behavioural feature path built from server-observed local events. The new `razor-trusted-behaviour-v1` schema has **34 ordered features** spanning velocity, monetary and quantity exposure, merchant/product novelty, approval/authorization activity and data reliability. It does not score risk, change the Phase 1 decision engine, grant an execution permit or feed the historical Layer 2 model. The extractor defaults to the instant just before the current proposal event, uses a persisted sequence to order equal timestamps, and excludes the current operation's later outcomes. Existing pre-journal history is explicitly incomplete and its history-dependent features are `null`.

The isolated Phase 7A-derived demonstration produced a cold-start vector, rapid and larger legitimate proposals, a one-to-one proposed/remaining budget ratio, retained uncertain money and quantity exposure, one observed idempotent retry, and delayed reconciliation visible only at a later cutoff. Online and exported replay vectors matched. This is engineering validation of feature timing and accounting, **not** detection accuracy or a fraud finding.

## Initial state and protection

Branch `main`, HEAD `13eacdfd7c281d127f879432676c064ca8318372`. Initial `git status --short` contained the same pre-existing modified tracked files listed in [Phase 7A](PHASE_07A_REPORT.md#final-status), including the two modified result JSON files, plus untracked prior-phase packages, reports, demos and tests. None was reset, stashed, committed, pushed or overwritten. Read the requested Phase 1/3/4A/4B/5C/5D/7A reports, original Layer 2 audit and relevant code, ADRs and `CLAUDE.md`; no repository `AGENTS.md` applied.

At start, the prior 35-hash list and four additional Phase 5C hashes verified **39/39**. The Phase 7A development output `razorbench/results/structured_intent_dev_v1/run.json` had SHA-256 `75bc815e3a058670af088b1cd8568628261f4a7fab77421d1348d86e9281517f`. These 40 entries were combined in `/tmp/razor-p6a-protected-before.sha256` and checked after implementation. Frozen splits, models, thresholds, previous RazorBench outputs, and historical results were not modified. No external provider operation was contacted.

## Historical Layer 2 feature audit

The historical LightGBM expects **45** columns from `layer2_detector/features.py:511–536`. The exact per-feature inventory, units, data source, timing, missing behavior and mismatch assessment is in [historical_layer2_feature_inventory.csv](phase06a/historical_layer2_feature_inventory.csv). Its groups are:

| Family | Count | Actual source and availability | Trust / mismatch |
| --- | ---: | --- | --- |
| Sequence | 13 | Full `session_events_df` grouped by session, including possible post-payment `confirm_payment` | Synthetic and, in diagnostics, caller-supplied; full sequence may be unavailable pre-dispatch. |
| Timing | 11 | Full session `latency_ms` records | Includes potentially later steps; absent values become zero/defaults. |
| Credential | 6 | Session consent token, global token history and `agent_type` | Caller/simulator assertions, not independently authenticated token reuse. |
| Velocity/drift | 10 | Chronologically accumulated transaction rows plus mandate/cumulative fields | Synthetic history includes denied/attack rows; cumulative and cadence fields may be asserted. |
| Transaction | 5 | Current transaction and mandate row | Floating amount, amount ceiling and cumulative spending may be caller controlled. |

The implementation extracts full-session features, and the model's single-row scorer zero-fills missing columns (`layer2_detector/model.py:150–153`). The original audit reproduced holdout AP **0.6111** on synthetic data; it also found a post-payment feature risk, synthetic shortcuts and no temporal or independent-generator holdout. None of those results was reinterpreted or rerun here. The new schema has different names, units, sources and missing semantics. `schema_v1.json` explicitly declares historical Layer 2 incompatibility. There is no padding, reordering, threshold change, model call or silent feature substitution.

## Event architecture and trust boundaries

`behaviour/events.py` adds an append-only SQLite `behaviour_events` table and a `behaviour_meta` coverage record. It reuses the existing single-host SQLite file. Event creation is internal-only: transaction callers cannot submit event history or source classifications through the API or MCP tools. The event includes UUID, monotone sequence, schema version, tenant/principal/agent, contract family/revision, optional operation reference, type, occurrence time, recording/availability time, source class and bounded JSON payload. It contains no credential, raw prompt, model label or private key. The journal is **ordinary database state**, not tamper-proof evidence.

| Observation | Writer and source classification | Persistence guarantee |
| --- | --- | --- |
| Contract registration and lifecycle | Trusted local authorization registry; signed contract metadata and locally managed state | Appended inside the registry writer transaction. A signature does not prove user consent. |
| Accepted proposal, identical retry, denied proposal | Authenticated agent through the local gateway; accepted product/price facts from the server-controlled catalog; denied proposal facts remain unverified attempt claims | Appended with operation creation or in a separate denial transaction after failed proposal. Invalid unauthenticated/malformed requests are not full financial observations. |
| Approval request, decision, revocation | Agent request and separately authenticated local principal decision | Appended in the approval transaction; development credentials do not prove production human presence. Expiry is time-derived and has no separate event yet. |
| Reservation, release, dispatch state | Authoritative local ledger state and money/quantity obligations | Appended in the same `BEGIN IMMEDIATE` accounting transition. Direct internal ledger calls may supply transaction facts without catalog verification; this is marked in payload. |
| Outcome and reconciliation | Trusted **local simulator** reconciliation | Appended with the deduplicated financial event/transition; no claim of verified external settlement. |

The existing MCP observation table contains tool digests and timestamps but lacks a trustworthy tenant/principal/agent association for feature joins. It is excluded from the trusted numeric path. No extra event broker, feature store or service was introduced. Journal write failure rolls back its accompanying local transaction; if reconciliation cannot record an event, the ledger remains restrictive/uncertain. Preexisting rows before first journal creation are not backfilled or presented as zero activity.

## Schema, formulas and feature availability

The machine-readable ordered schema is [schema_v1.json](../../behaviour/schema_v1.json); the [feature dictionary](PHASE_06A_FEATURE_DICTIONARY.md) specifies each of the 34 formulas, units, sources, scopes, null behavior and limits. Feature families comprise 7 velocity/retry/denial/completion features, 10 monetary/current-amount features, 9 merchant/product/quantity features, 4 approval/revision features and 4 reliability features. The schema's 34 names are the only vector fields. Operational IDs, event sequences, source details and cutoffs stay in separate audit metadata, not in numeric columns.

The default `TrustedFeatureExtractor.extract(tenant, operation_id)` finds the immutable accepted proposal event. Its server-resolved current facts are included, while prior history uses `(recorded_at, sequence)` earlier than the proposal sequence. A later explicit cutoff is available for historical replay; without an equal-time sequence it conservatively excludes equal-time events. An event's `occurred_at` never makes it visible before `recorded_at`. Server clock regression is clamped to the previous journal recording time, and sequence breaks ties. All events for the **current operation** are removed from its historical inputs, even when replayed after its settlement. This prevents current approval or outcome leakage into its earlier decision vector.

Agent velocity, novelty, approvals and completion counts use `(tenant, principal, agent)` history. Monetary/quantity availability and recent allocations use `(tenant, principal, stable contract family)` across agent/revision changes, matching the ledger account. Only INR and `each` quantity units are represented; no currency conversion or cross-merchant SKU equivalence occurs. Committed, reserved and uncertain exposure are mutually exclusive reservation states, avoiding double count. The 24-hour allocated amount measures allocation activity even if later released; current reserved exposure is a separate feature. Local provider uncertainty stays in exposure until reconciliation becomes available.

If an existing database had contracts, approvals, operations, reservations or MCP observations before journal creation, `prior_history_unavailable=1`. Then history-dependent features are `null`, `history_complete=0`, `cold_start=null`; only the current catalog-resolved proposed amount remains usable. New stores can report a true cold start (`cold_start=1`, prior proposals zero). Missing ratio denominators and no previous attempt are `null`, not synthetic zero. Replay detects missing proposal or reservation journal events in a new fully covered store and refuses to export them silently.

## Offline replay, isolation and manipulation limits

`python -m behaviour.replay --db PATH --tenant TENANT --output NEW_DIR` exports `vectors.jsonl` separately from `operational_index.jsonl` and `availability.jsonl`; no label, scenario family, future event, raw operation ID or credential map enters the vector file. The exporter refuses an existing directory and writes a manifest with schema/database hashes, versions, Git state, coverage and missing-event counts. The online and offline paths call the same extractor and use the same proposal cutoff. [Developer instructions](../../behaviour/README.md) describe usage.

An authenticated agent can generate many distinct proposals or denied attempts and thereby influence velocity/denial features. Identical proposal retries are counted separately from unique accepted attempts; denials are deduplicated by operation reference, but varying references still influence counts. Caller-provided prices, product descriptions and history are not feature inputs. The server clock and local catalog are trusted only in this simulation. A privileged process/DB operator or uninstrumented external execution path is outside this boundary. No behavioural feature is currently an automatic block or fraud accusation.

## RazorBench development validation and offline demo

The demo reuses the Phase 7A structured v2 local fixture rather than changing the historical v1 RazorBench runner. It uses fixed clear risk, authenticated *fixture* principal approvals, ephemeral keys and the isolated simulated provider. It does **not** evaluate the historical model or provisional semantic labels. Final output is [run.json](../../behaviour/results/phase06a_demo_v1_1/run.json); an earlier exploratory `phase06a_demo_v1` output was retained separately after the family-scope correction.

Command: `.venv/bin/python -m scripts.demo_trusted_behaviour --output behaviour/results/phase06a_demo_v1_1/run.json` (new-path, exit 0). Observed:

- Cold start: `prior_unique_attempts_24h=0`, `cold_start=1`, signed family available authority **1,000,000 INR minor units**.
- Rapid proposals at the same timestamp: two prior unique attempts; the larger three-unit proposal was **1.5×** the mean prior proposal amount. Zero seconds between recorded proposals was retained by sequence ordering, not interpreted as fraud.
- Later near-budget proposal: committed **600,000**, uncertain **200,000**, available **200,000** minor units; proposed **200,000**, ratio **1.0**. Current rice had two uncertain `each` units and two units remaining. One identical retry was separately observed; one contract revision did not reset family obligations.
- The earlier snapshot stayed byte-equivalent after delayed local reconciliation. A later cutoff showed `budget_uncertain_minor=0` and four known commits. Caller-supplied fabricated behavioural statistics were rejected by the strict request schema.
- Offline export contained **7 proposal vectors**; online/offline values for the selected proposal were identical. Final unique local simulator effects: **4**; v2 milk added **0**. External execution authorization remained false.

No classifier score, precision, recall or fraud-loss metric was computed. The historical RazorBench scenario runner is still v1-centered; full v2 stateful benchmark coverage remains a separate fixture task. Original pilot, expanded dataset, corrected pilot and quarantined candidate outputs were untouched.

## Tests and protected artifacts

- Initial Phase 7A full-suite evidence: **274 passed**, zero failures/skips.
- Existing relevant checks after initial journal integration: `.venv/bin/pytest -q tests/test_authorization.py tests/test_financial_ledger.py tests/test_execution_firewall.py tests/test_structured_intent_v2.py` → **108 passed**.
- New focused tests: `.venv/bin/pytest -q tests/test_trusted_behaviour.py` → **13 passed** after the final missing-journal-event regression. These cover cold start, equal-time ordering, retries, delayed reconciliation, current-operation exclusion, family/agent isolation, quantity/money state, revision continuity, incomplete history, strict input rejection, replay parity, schema incompatibility and missing-event detection.
- Relevant focused final: `.venv/bin/pytest -q tests/test_trusted_behaviour.py tests/test_structured_intent_v2.py tests/test_execution_firewall.py tests/test_financial_ledger.py tests/test_authorization.py` → **120 passed** before the last one-test export-integrity addition. The final new focused run above covered that addition.
- An initial full suite completed at **286 passed, two existing joblib/NumPy warnings** while the final missing-event export check was being added. The final post-change command `.venv/bin/pytest -q` completed at **287 passed, 0 failed, 0 skipped, two existing joblib/NumPy deprecation warnings**, 121.44 seconds. It is the authoritative final regression result.
- Protected check: `sha256sum -c /tmp/razor-p6a-protected-before.sha256` → **40/40 matched**, including the 39 earlier protected entries and the Phase 7A development output. No frozen or historical artifact changed.

## Phase 6B experimental readiness

| Experiment | Recommendation | Reason |
| --- | --- | --- |
| Reproduce historical Layer 2 | **Historical baseline only** | Its synthetic 45-column pipeline can be rerun without changing it, but cannot be equated to the trusted schema or trusted serving data. |
| Train a new supervised behavioural model | **No-go** | New journal has only local fixture trajectories; RazorBench's 64 cases/32 paired design groups and all labels remain provisional. The original synthetic holdout has temporal and generator shortcuts and lacks trusted raw event histories. |
| Exploratory statistical/anomaly summaries | **Go for offline development only** | Use transparent robust counts/ratios and compare benign unusual activity; no automatic holds from these features yet. |
| Probability calibration or selective intervention | **No-go** | No independent, sufficiently sized, outcome-labeled calibration groups or delayed-label process. |
| Independent final evaluation | **No-go** | Final/unseen/shift candidates have one paired group each, author-visible and not independently reviewed; real external generalization is unmeasured. |

For a later supervised comparison, first collect independently verified, consented event trajectories and outcome labels with explicit decision-time availability, then predeclare entity/time/template splits and compare deterministic rules, logistic regression and gradient-boosted trees before considering sequence models. Analyze review burden and false holds at fixed utility, calibrate on independent groups, and reserve a genuinely untouched future evaluation set. No model was trained, tuned or deployed in this phase.

## Files changed, limits and final status

Added `behaviour/{__init__,events,features,replay,schema_v1.json,README.md}`, the two separately versioned local demo outputs, `scripts/demo_trusted_behaviour.py`, `tests/test_trusted_behaviour.py`, this report, the feature dictionary and the 45-row historical inventory CSV. Changed `authorization/registry.py`, `financial_ledger/ledger.py` and `execution_firewall/local.py` only to append observation records in existing SQLite transaction boundaries. No dependency, ML artifact, model threshold, payment endpoint or frontend changed.

This is a single-host local simulation journal; it does not prove external merchant/provider facts, host integrity, production human identity or resistance to deliberate behavioural poisoning. Older databases remain incomplete until a separately designed trusted migration/snapshot process exists. MCP observations lack safe identity joins. Out-of-order real provider events and distributed clock guarantees require later work. Phase 6B research data and human review are the primary blockers, not an automatic reason to alter deterministic financial controls.

Final branch and HEAD remain `main` / `13eacdfd7c281d127f879432676c064ca8318372`. The pre-existing modified tracked files and two modified result JSON files remain. New Phase 6A work is uncommitted under previously untracked directories plus the new `behaviour/`, script and test. No reset, stash, commit, push, external payment operation or model download occurred.

Exact final top-level `git status --short`:

```text
 M console/app.js
 M console/index.html
 M layer3_intent/detector.py
 M layer3_intent/evaluate.py
 M layer4_evidence/__init__.py
 M layer4_evidence/actions.py
 M layer4_evidence/assembler.py
 M main.py
 M pipeline.py
 M requirements.txt
 M results/a6_evidence_packet.json
 M results/console_demo_state.json
 M scripts/demo_a6_catch.py
 M scripts/demo_a6_evidence_packet.py
?? authorization/
?? behaviour/
?? docs/upgrade/
?? docs/upgrade_audit/
?? execution_firewall/
?? financial_ledger/
?? razor_mcp/
?? razorbench/
?? scripts/demo_authorization.py
?? scripts/demo_execution_firewall.py
?? scripts/demo_financial_ledger.py
?? scripts/demo_mcp_firewall.py
?? scripts/demo_structured_intent_v2.py
?? scripts/demo_trusted_behaviour.py
?? tests/test_authorization.py
?? tests/test_execution_firewall.py
?? tests/test_financial_ledger.py
?? tests/test_mcp_firewall.py
?? tests/test_phase1_decision.py
?? tests/test_razorbench.py
?? tests/test_razorbench_dataset_v2.py
?? tests/test_razorbench_evaluation_v2.py
?? tests/test_razorbench_quality.py
?? tests/test_structured_intent_v2.py
?? tests/test_trusted_behaviour.py
```

The initial top-level status was identical except that `?? behaviour/`, `?? scripts/demo_trusted_behaviour.py` and `?? tests/test_trusted_behaviour.py` were absent. Changes inside the already untracked `authorization/`, `execution_firewall/`, `financial_ledger/` and `docs/upgrade/` trees are listed by file above rather than individually by this top-level Git view.
