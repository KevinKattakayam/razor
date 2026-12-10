# Phase 6B — Exploratory behavioural intelligence

## 1. Executive summary

Implemented a **read-only, shadow-only** analysis layer over the 34 server-derived Phase 6A features. It emits grounded observations about velocity, monetary and quantity exposure, merchant/product novelty, sequential attempts, and amount deviation. It returns explicit insufficient-history and unavailable states; it has no fraud probability, universal anomaly score, payment verdict, or execution authority. A local development run analyzed 14 proposal vectors and five selected operations. A legitimate high-value purchase had robust amount deviation 3.372, illustrating why deviation is not maliciousness. The existing quantity ledger denied a pressure operation independently of this analysis. No model was trained, tuned, scored, or connected to operational routing.

## 2. Initial state and artifact protection

Initial branch `main`, HEAD `13eacdfd7c281d127f879432676c064ca8318372`; the working tree was already dirty from prior phases. Tracked modifications included `console/app.js`, `console/index.html`, `layer3_intent/{detector,evaluate}.py`, `layer4_evidence/{__init__,actions,assembler}.py`, `main.py`, `pipeline.py`, `requirements.txt`, `results/{a6_evidence_packet,console_demo_state}.json`, and two A6 demo scripts. Prior authorization, ledger, firewall, MCP, RazorBench, behaviour, docs, and tests were untracked. All were preserved. No repository `AGENTS.md` applied. The applicable `CLAUDE.md` and prior phase documents were consulted.

The prior Phase 6A 40-hash list matched **40/40** at start. Four additional Phase 6A files were added to the protection list: both `behaviour/results/phase06a_demo_v1*/run.json` outputs, `behaviour/schema_v1.json`, and `docs/upgrade/phase06a/historical_layer2_feature_inventory.csv`. `/tmp/razor-p6b-protected-before.sha256` records **44** initial hashes. No frozen data, model, threshold, previous benchmark, provisional annotation, or quarantined partition was edited.

## 3. Feature suitability assessment

The complete 34-row matrix is [feature_suitability_matrix.csv](phase06b/feature_suitability_matrix.csv). It records type, units, expected range, actual observed range, missingness, cold-start values, source reliability, manipulation limits, and descriptive suitability. The machine-readable raw assessment is [feature_quality.json](../../behaviour/results/phase06b_development_v1_1/feature_quality.json).

Across **14** development proposal vectors, 30 features had no missing values. `seconds_since_previous_attempt`, `proposed_vs_prior_mean_ratio`, and `history_age_seconds` were each missing once at cold start; `proposed_to_available_ratio` was missing twice when an available-authority denominator was unavailable or zero. Three features were constant in this fixture: approval rejections and revocations were zero, and journal history coverage was complete. Eight were near constant. There were **24** pairs with absolute sample Pearson correlation at least 0.95, mostly because the fixture spans one short trajectory, several windows contain the same proposals, and account totals are arithmetically related. These correlations do not establish general redundancy. An incomplete pre-journal history remains `null`, distinct from observed zero.

Reliability varies by feature: accepted catalog and ledger financial facts come from local server state; authenticated agent attempts are server-observed but agent-influenceable; approval events use development principal credentials; provider outcomes are local simulator facts. None proves real merchant settlement or human presence. An attacker can inflate attempt and denial counts; idempotent retries are counted separately. Product identity is merchant-scoped, quantity unit is `each`, and the present fixture is INR-only. The local data is neither population-representative nor an independent sample.

## 4. Analysis methods and mathematics

`behaviour/analysis.py` validates the exact `razor-trusted-behaviour-v1` ordering, types, source class, cutoff, and history completeness before reading any reference. Prior amount references are restricted to the same tenant, principal, agent, currency and persisted `(recorded_at, sequence)` cutoff. Current-operation outcomes and later reconciliation are excluded.

| Method | Definition | Availability and interpretation |
| --- | --- | --- |
| `none` | Emit no observations. | Always a comparison baseline. |
| `fixed` | Report observed budget utilization at illustrative 0.8; outstanding uncertainty; remaining quantity at or below one `each`; new merchant/product after prior history. | Descriptive; hard budget/quantity checks remain in the existing ledger. |
| `median` | `proposed_minor / median(prior same-currency proposed amounts)`. | At least five prior proposals, positive median. Proposal history is not completed-purchase history. |
| `mad` | `(proposed_minor - median) / (1.4826 × median(|prior - median|))`. | At least eight prior proposals and nonzero MAD; otherwise explicit insufficiency or zero-dispersion state. This is not a fraud probability. |
| `sequential` | Report observed 1-hour unique attempts, 24-hour retries, denials, and approval requests at illustrative levels 3/2/2/3. | Counts are not attack labels; they may be agent-influenced. |

Parameters in `AnalysisConfig` are **unvalidated development illustrations**, not learned or optimized thresholds. There is no fitted normalization, composite score, classification, automatic hold, or blocking effect. Incompatible currencies cannot enter the amount reference. Existing Phase 6A quantity and monetary features report distinct committed, reserved, and uncertain obligations without adding them twice.

## 5. Behavioural evidence and missing history

The `razor-behaviour-analysis-v1` result contains feature schema version, logical cutoff timestamp, source classification, full feature vector, per-method state and reference count, configured parameters, structured observations, explanations, limitations, `execution_authorized=false`, and `decision_effect=none_shadow_only`. An observation names the exact feature values and any reference median/MAD/count. It does not export an identifier as a numeric model feature. History unavailable before the journal yields `unavailable`; short history yields `insufficient_history`; zero MAD yields `unsupported_zero_dispersion`. A cold-start vector contains observed zero prior activity only where the journal is complete; it cannot create a meaningful median or deviation.

## 6. Representative development results

The final local output is [run.json](../../behaviour/results/phase06b_development_v1_1/run.json), with [five analysis records](../../behaviour/results/phase06b_development_v1_1/analyses.json) and [summary](../../behaviour/results/phase06b_development_v1_1/SUMMARY.md). `phase06b_development_v1` was retained as an earlier exploratory output; `v1_1` reflects corrected same-currency reference accounting. Both are new separate paths. The run generated ephemeral development signing keys and isolated SQLite state, reused the Phase 7A local provider fixture, and did not contact an external provider.

| Selected operation | Prior same-currency proposals | Actual observation | Existing hard-policy result | Analysis time |
| --- | ---: | --- | --- | ---: |
| `rice-ok` | 0 | Cold start; median and MAD insufficient. | Proposal accepted. | 1.203 ms |
| `substitute-ok` | 3 | New product; rapid proposals, denials and approval volume. | Proposal accepted. | 1.197 ms |
| `legitimate-high` | 10 | Prior median/MAD available; robust deviation **3.372453797382976**; local uncertainty visible. | Proposal accepted and locally executed after fixture approval. | 1.450 ms |
| `pressure` | 12 | Budget utilization 1.0, quantity remaining 0, uncertain exposure, retries and denials. | Reservation denied: `insufficient_quantity_authority`. | 1.689 ms |
| `post-reconcile` | 13 | Uncertainty no longer present at later cutoff; exposure/quantity pressure remains. | Proposal accepted; no execution implied. | 1.534 ms |

The development fixture recorded **four unique local simulated provider effects**. Two identical retries did not add effects. Two prohibited milk proposals were denied by existing deterministic v2 controls; the quantity pressure proposal was denied by the existing ledger. A later simulated reconciliation did not change the earlier `pressure` feature snapshot. Fixed clear risk and automatically granted **fixture** approval were used; this does not evaluate historical ML, real human consent, or real external prevention. An accepted new merchant could not be demonstrated under the fixture's signed one-merchant contract, and is explicitly unsupported instead of being fabricated.

## 7. Temporal, identity and model isolation

The analysis reads an isolated Phase 6A snapshot and a read-only SQLite reference query. A test appends an event at the same timestamp after the target proposal and confirms the earlier analysis is byte-for-byte unchanged. Another test verifies that foreign tenant, principal, agent and currency references are excluded. The Phase 6A extractor already excludes outcomes of the current operation, later settlement and future events; the result includes no ground truth, scenario family, credential map or evaluator-only identifier. Offline export and online extraction remain the same Phase 6A code path. The new CLI cannot grant execution; application, diagnostic, MCP, ledger and provider routing were not modified.

Historical Layer 2 remains the 45-column synthetic LightGBM diagnostic baseline described in [the Phase 6A inventory](phase06a/historical_layer2_feature_inventory.csv). Its feature semantics and source trust differ from these 34 features. No padding, reordering, reinterpretation, model invocation, direct accuracy comparison, or threshold change was performed.

## 8. Developer interface and reproducibility

[Usage instructions](PHASE_06B_USAGE.md) document `inspect`, `analyze`, `quality`, and `demo`. The demo command was:

```bash
.venv/bin/python -m behaviour.cli demo --output behaviour/results/phase06b_development_v1_1
```

It exited 0, wrote 14 vectors and five analyses, and refuses to overwrite an existing output directory. The output includes feature/analysis versions, illustrative configuration, feature schema SHA-256, Phase 6A demo hash, feature export manifest hash, commit and dirty status, unsupported capabilities, and individual analysis timings. The SQLite fixture is intentionally temporary; exported vectors can be quality-checked, while fresh per-operation analyses require an authoritative local journal. This makes provenance and availability limits explicit.

## 9. Testing and integrity

The new `tests/test_behaviour_analysis.py` contains **11** focused tests for formulas, zero dispersion, cold start, currency and identity isolation, equal-timestamp future exclusion, schema rejection, quality checks, output leakage, read-only behavior, configuration validation, and ledger independence. After final changes:

```text
.venv/bin/pytest -q tests/test_behaviour_analysis.py tests/test_trusted_behaviour.py
24 passed in 14.11s

.venv/bin/pytest -q
298 passed, 0 failed, 0 skipped, 2 existing joblib/NumPy deprecation warnings in 84.60s

sha256sum -c /tmp/razor-p6b-protected-before.sha256
44/44 matched
```

Phase 6A's pre-implementation reported full result was 287 passed. The read-only regression checks verify analysis cannot alter simulator effects or SQLite state; the existing full suite covers deterministic authorization, v2 product/quantity enforcement, diagnostic isolation and disabled external write routes.

## 10. Files and dependencies

Added `behaviour/analysis.py` (methods/evidence), `behaviour/quality.py` (34-feature suitability assessment), `behaviour/cli.py` (inspection and local run), `tests/test_behaviour_analysis.py`, this report and [usage guide](PHASE_06B_USAGE.md), [feature suitability matrix](phase06b/feature_suitability_matrix.csv), and two separately versioned `behaviour/results/phase06b_development_v1*` outputs. No dependency, operational decision engine, provider route, model, dataset or historical result was changed.

## 11. Future trusted trajectory dataset requirements

Collect consented, independently authenticated **trajectories**, not isolated labeled rows: proposal and retry timing, catalog-resolved item/merchant facts, principal approval decisions, ledger allocation, uncertain and reconciled outcomes, contract revisions, and source/availability timestamps. Preserve separate labels for hard-policy violations, semantic divergence, agent manipulation, legitimate unusual activity, and provider uncertainty; obtain independent reviewer adjudication with rationale. Group related operations by principal, agent, contract family, merchant and time as required by the experiment. Specify the intended holdout and intervention cost before sizing development, calibration and evaluation sets. Keep quarantined final candidates untouched. Determine whether historical raw events can be reconstructed at genuine decision cutoffs before reuse; the old 45-column aggregate data cannot be relabeled as trusted trajectories. Synthetic-only scenarios can test engineering behavior but cannot establish deployment prevalence or calibration.

Supervised training and calibrated probabilities are **no-go**: current trusted data is one local fixture with 14 correlated proposal vectors, RazorBench labels are provisional, and independent trajectory groups and post-outcome review are insufficient. Exploratory descriptive analysis is appropriate for development only. Phase 7B semantic work requires independently reviewed intent and ambiguity cases, item-level authoritative facts, explicit source provenance, and evaluation separated from deterministic v2 enforcement. It must not convert these observations into authorization decisions without new evidence and review.

## 12. Remaining limitations and final status

The local simulator, development identity credentials and catalog do not establish real user presence, merchant facts or payment settlement. Reference amounts are accepted **proposals**, not all successful purchases. Attempt counters can be manipulated by an authenticated agent; unknown prior history cannot be reconstructed. Current MCP observations lack safe tenant/identity joins. The fixture does not meaningfully vary merchant, currency, quantity unit or long-term timing; its correlations and observed ranges must not be generalized. No fraud rate, PR-AUC, ROC-AUC, detection improvement, external payment protection, or publication readiness is claimed.

Final branch and HEAD remained `main` / `13eacdfd7c281d127f879432676c064ca8318372`. All pre-existing tracked modifications and both modified result files remained. Phase 6B additions are untracked within already untracked `behaviour/` and `docs/upgrade/`, plus a new untracked test. No reset, stash, commit, push, model download or provider network operation occurred. The final top-level `git status --short` is the same as the initial state except for those additions, which Git summarizes under the existing untracked directory entries and `tests/test_behaviour_analysis.py`.
