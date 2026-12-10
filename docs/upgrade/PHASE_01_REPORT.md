# Razor Phase 1 · Decision correctness and reproducibility

## Executive summary

Layer 2 attack with clear intent and passing mandate checks now routes to pending review. Every current evaluation is a simulation and denies financial execution. The two provider write endpoints return HTTP 403. The auto responder records operational recommendations locally. Layer 3 evaluation records its backend and refuses to substitute a different one.

## Source and audit findings

Source commit `13eacdfd7c281d127f879432676c064ca8318372`, branch `main`, two commits ahead of `origin/main`. Initially, `results/a6_evidence_packet.json` and `results/console_demo_state.json` had user changes and `docs/upgrade_audit/` was untracked. The eight audit reports guided this phase. Inspection confirmed the precedence bug, caller-controlled authority and budget, missing provider interception and backend discrepancy. The initial test suite independently reproduced 93 passing tests.

## Root cause and authoritative decision table

Previously Layer 4 assigned an operational route from V6, replay, generic Layer 1 failure and Layer 3 flags. The separate disposition function blocked selected routes, handled Layer 2 suspicious and otherwise approved, including an attack without a replay indicator. The pipeline's missing-vector sentinel was also an attack verdict. The new test initially failed with `assert 'approved' != 'approved'`.

`layer4_evidence.assembler.decide` is now authoritative. First matching row wins. The raw layer results stay in evidence, including signals that did not determine the primary reason.

| Priority | Condition | Previous handling | New analytical disposition and route |
|---|---|---|---|
| 1 | Layer 1 fails or records failed checks | Blocked on declared failure, sometimes with replay as primary route | Blocked. V6 retains legacy fraud-contest routing recommendation. Other failures use merchant-should-accept. |
| 2 | Layer 1 missing, unsupported or failed-check collection malformed | Could fall through to approval | Blocked and review required |
| 3 | Layer 3 flags intent | Blocked, with replay able to supply primary route | Blocked and escalation recommended |
| 4 | Layer 2/3 verdict unavailable or unsupported, or Layer 2 evidence/score/replay indicator invalid | Could fall through to approval | Blocked and review required |
| 5 | Layer 2 attack or valid token-reuse signal | Attack alone approved. Replay routed as fraud-contest. | Pending review. The signal does not establish confirmed fraud. |
| 6 | Layer 2 suspicious | Pending re-authorization | Pending re-authorization and step-up review recommended |
| 7 | Layer 1 pass, Layer 2 pass, Layer 3 clear | Approved | Approved analytically with no escalation recommended |

All 12 supported Layer 1/2/3 combinations are covered by parameterized tests. Threshold policy can configure scoring but cannot override the table. The decision object is frozen. Narratives and local reviewer records have no authority to change it.

## Trust boundary and execution state

| Input | Phase 1 trust |
|---|---|
| Mandate, validity, lifecycle, scope and agent/key registry | Caller assertions checked for internal consistency. The server has no independent identity, signature or mandate registry verification. |
| Cumulative spend and remaining budget | Caller assertions. V7 compares supplied spend against supplied limit. Remaining budget establishes no authoritative state. |
| Behavioral features and session/prior history | Caller assertions. A full finite numeric vector is required for diagnostic scoring. History is not authenticated. |
| Merchant identity | Server-configured merchant scope. Body merchant selection is ignored. Shared console authentication grants endpoint access without establishing agent, merchant or customer authority. |
| Transaction, cart, payee, timestamps, fulfillment and source content | Unverified caller assertions. |
| External approval or verification flags | Ignored for promotion and execution. Local reviews remain workflow records. |
| Server decision, policy and model | Internally computed analytical state and locally configured inputs. Their use does not authenticate supplied facts. |

Evidence v1.1 adds a typed decision object with analytical disposition, routing recommendation, reasons, simulation mode, execution permission, independent financial fact verification, action requested and attempted, verified provider outcome and verified payment prevention. Simulation has false execution, attempt and prevention flags and null provider outcome in every disposition. Observation and enforcement need new trusted entry points. Simulated holds do not claim payment prevention. A failure-configured provider double confirms the simulation responder never attempts a call.

## Files and API migration

- `layer4_evidence/assembler.py` centralizes decisions and serialization. Legacy `transaction_disposition`, `liability_determination` and `liability_reason` remain serialized aliases. Read `decision` for new integrations. Routing labels are operational recommendations. Legacy route/action arguments remain accepted without authority.
- `pipeline.py` validates diagnostic feature completeness and nested record containers, emits unavailable evidence for feature/model failures, and records model and embedding provenance. Invalid record containers can return HTTP 400.
- `main.py` retains authenticated write URLs with HTTP 403 and no client creation. Demo reauthorization keeps the case pending review. Console workflow status and analytical decisions are separate. Historical demo artifacts are projected through current decision semantics on read.
- `layer4_evidence/actions.py` records recommendations without dispatching, and its package description reflects the advisory surface.
- `console/index.html` and `console/app.js` label simulation, trust and execution limits, correct threshold help, show simulated totals and remove the unsupported escalation action.
- `layer3_intent/detector.py` makes runtime fallback visible. `layer3_intent/evaluate.py` requires a CLI backend and new output path. Python callers can use default TF-IDF and receive the report in memory.
- The two `scripts/demo_a6_*.py` scripts describe diagnostic decisions. The evidence demo no longer requests a remote narrative. Its default output paths still write historical demo artifacts and the audit DB, so the script was excluded from this run.
- `tests/test_phase1_decision.py` adds decision, trust, provider, API/evidence and evaluation checks. Existing test expectations were retained.

## Backend and reproducibility

The historical Layer 3 report records `sentence-transformers/all-MiniLM-L6-v2`, threshold 0.2705 and I1 recall 17/69. It records no model revision or dependency lock. The transformer and its dependencies are unavailable locally. Strict evaluation exited 1 on `ModuleNotFoundError` before evaluating data. It did not produce a fallback report. Diagnostic runtime intentionally selects TF-IDF and logs fallback when an explicitly requested local transformer is unavailable.

The isolated TF-IDF comparison reproduced the audit at threshold 0.02098459765211788, I1 TP 46/69 and precision 46/46, I4 TP 3/69 and precision 3/8. Existing train-only calibration was exercised to reproduce the historical audit run. Runtime thresholds and frozen artifacts were preserved. New metadata records requested and resolved backend, available model name/revision, fallback reason, Python 3.12.3, NumPy 2.5.2, pandas 3.0.5, scikit-learn 1.9.0 and PyArrow 25.0.1. TF-IDF has no transformer checkpoint revision. Historical demo scripts still combine the saved threshold with diagnostic TF-IDF and serve as illustrations.

## Validation

Python commands used `PYTHONDONTWRITEBYTECODE=1`. Pytest also used `PYTHON_DOTENV_DISABLED=1` to keep repository dotenv secrets out of test loading. API tests use in-process ASGI transport, fixture authentication, model and provider doubles, and temporary SQLite. An intermediate synchronous test-client attempt stalled and was interrupted before switching transport.

| Command | Result |
|---|---|
| `.venv/bin/python -m pytest tests/test_phase1_decision.py -q -p no:cacheprovider` before fix | 1 failed, 0 passed, 0 skipped, exit 1. Attack became approved. |
| `.venv/bin/python -m pytest tests -q -p no:cacheprovider --ignore=tests/test_phase1_decision.py` before fix | 93 passed, 0 failed, 0 skipped, 2 warnings, 4.31 s. |
| `.venv/bin/python -m pytest tests/test_phase1_decision.py -q -p no:cacheprovider` after fix | 33 passed, 0 failed, 0 skipped, 2.02 s. |
| `.venv/bin/python -m pytest tests -q -p no:cacheprovider` after fix | 126 passed, 0 failed, 0 skipped, 2 existing joblib/NumPy warnings, 4.00 s. |
| `.venv/bin/python scripts/check_layer2_regression.py results/layer2_model.joblib` | Exit 0. Same-model precision 0.6719367589 and recall 0.5629139073. |
| `.venv/bin/python -m layer3_intent.evaluate --backend sentence-transformers/all-MiniLM-L6-v2 --output /tmp/razor-phase1-eval.iGT0Ju/transformer.json` | Exit 1 as expected. Backend unavailable. |
| `.venv/bin/python -m layer3_intent.evaluate --backend tfidf_domain_sentence_embedding --output /tmp/razor-phase1-eval.iGT0Ju/tfidf.json` | Exit 0. Reproduced TF-IDF comparison above. |
| `node --check console/app.js` and `git diff --check` | Exit 0. No interactive browser validation was run. |

The Layer 2 holdout AP 0.6111 and Layer 1 9.27% synthetic legitimate false-positive rate are from the completed audit. The full Layer 1 batch and Layer 2 evaluator were not repeated because their scoring code and data were unchanged. The Layer 2 gate's known differences from the evaluator remain due to different token-history scope. Decision routing changes are separate from detection accuracy.

## Remaining limits and Phase 2 prerequisites

Layer 1 retains floats, caller-supplied time, simulated identity and budget checks. There is no signed mandate, atomic ledger, transaction-bound step-up or non-bypassable payment integration. Provider wrappers remain library code with unverified account capabilities. SQLite evidence is replaceable, has limited tenant isolation and separates packet and ledger commits. Shared authentication, local rate limits, webhook acknowledgement without durable ingestion and synthetic benchmark limitations remain. Deeper malformed inputs and storage failures can still cause unsuccessful requests.

Phase 2 requires an authoritative principal, mandate and spending contract, a canonical transaction identity and a verified payment interception and reconciliation contract. See [ADR-001-execution-firewall.md](ADR-001-execution-firewall.md).

## Protected artifact integrity

All 15 digests captured before edits matched on post-change verification, including the two user-modified result files. The manifest below records both states.

```text
b0ff19c0a6c83502074f7849e10b372c271faf76ca2017ca8b99b27f4964846a  results/a6_evidence_packet.json
c3fead8a1a52feebeb3bacebaa09c5d5616c2c394d2d6d78aac8e9b479e0f2cc  results/console_demo_state.json
c646cb6cf2118ef4e3af71a8c561dec57a2709ff2880575a68c7e26cebbbb8d8  results/evidence_audit.sqlite
ae8ed6ac1bb80d1cd591fab9514af9641eaefcfa51002318ca8f019eef6789c3  results/holdout_split.json
4fa40d87deb51a917be915f74cc1b28856f4f3bb84f6f069d57bef3bf4221c61  results/layer2_cost_optimization.png
26ff8e2b062d7837ad13dc4f85424f6ca34bc12c0ed0457c412c24a64d759757  results/layer2_evaluation.md
846781377149837d548eb2edf26d2d03612bebe86a3f308e974bcd3e70697b5f  results/layer2_feature_importance.png
e7474726adcc7e561f40d344c57a0ff4bcafd20947512307750a29a5006b372f  results/layer2_model.joblib
1577b88aad410ca2782ebc0f028c9403f3491029f1e5918037034e295f210193  results/layer2_model.joblib.metadata.json
1c3839bee687aa144bf0a26478b137433ea0929b4946c596f62edbc6e523f937  results/layer2_shap_summary.png
b8ba0148260ea0739f4289cc37ab3eabef3fed6a19cd711de8befc884052b0c0  results/layer3_evaluation.json
56192a6a89338746257223121c8948ae0b4d0f13c86357bdaafacb0565022d53  simulator/data/generation_metadata.json
08ccd381c6c92df604957310c542b217b6c6b204e7d61f2dae52eee81b67756b  simulator/data/mandates.parquet
1013a8c121c1d78c663ad0a00b8bf353240c9946d933d13187d8088d820fde98  simulator/data/session_events.parquet
b86f1416554c7308eab18bad9d760a37a610f9091dab9d89eab338e24284df69  simulator/data/transactions.parquet
```

## Final Git status

```text
## main...origin/main [ahead 2]
 M console/app.js
 M console/index.html
 M layer3_intent/detector.py
 M layer3_intent/evaluate.py
 M layer4_evidence/__init__.py
 M layer4_evidence/actions.py
 M layer4_evidence/assembler.py
 M main.py
 M pipeline.py
 M results/a6_evidence_packet.json
 M results/console_demo_state.json
 M scripts/demo_a6_catch.py
 M scripts/demo_a6_evidence_packet.py
?? docs/upgrade/
?? docs/upgrade_audit/
?? tests/test_phase1_decision.py
```
