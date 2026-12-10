# Razor technical audit: independent review summary

**Audit date:** 2026-12-09. **Commit:** `13eacdfd7c281d127f879432676c064ca8318372` (`main`, two commits ahead of `origin/main`). **Working tree at start:** user-modified `results/a6_evidence_packet.json` and `results/console_demo_state.json`; no other tracked changes. **Working tree at completion:** the same two user modifications plus eight new files under `docs/upgrade_audit/`. No application code, frozen split, datasets, model or reported result was changed; no commits or remote changes were made. All provider-changing operations were skipped. Evidence labels below: **execution**, **code**, **documentation**, **inferred**, **unverified**. Severity is conditional on using this as a real payment control.

## Executive judgment

Razor is a useful **synthetic research and demonstration scaffold**, but it is not yet a secure agentic payment gate. Its four layers compute an explanatory packet from largely caller-supplied facts. No code path prevents the proposed transaction from reaching a provider. Most consequentially, an isolated Layer 2 `attack` verdict can be returned as `approved` (**execution**, `layer4_evidence/assembler.py:32-51`). The authorization layer checks format and consistency of a supplied mandate, not its authenticity (**code**, `pipeline.py:20-33`, `layer1_verifier/checks.py:333-464`). The next architecture should center on a trusted pre-payment order/authority boundary, atomic spend accounting and exact-order approval; models should remain advisory until independently validated.

## Current architecture and verified capability

FastAPI `main.py:218-225` accepts a Basic-authenticated JSON request. `pipeline.py:17-48` runs Layer 1 V1–V8, loads a LightGBM model for supplied 45-feature vector, fits/scores Layer 3 purpose-versus-cart rules, assembles a Layer 4 packet, and writes SQLite evidence. `main.py:83-101,243-255` independently serves three fixed demo rows to a plain HTML/JS console. Webhook HMAC verification exists but its endpoint only acknowledges (`main.py:227-241`, `integrations/razorpay/webhooks.py:13-21`). Provider REST methods exist as wrappers but were not exercised. **Code.**

Verified: 93 safe tests pass; model artifact loads with 45 ordered features matching `FEATURE_COLUMNS`; frozen split contains 400 train/100 holdout mandate IDs with no overlap; Layer 1/2/3 offline scripts execute; JSON/SQLite demo storage, local HMAC audit chain, local rate limiting and policy file code exist. **Execution/code.**

Only simulated, mocked or partial: V6 “key attestation” compares agent-type strings; V5 validates a caller-supplied ID/registry; cumulative spend is supplied by caller; I2 reputation is supplied in data and A6 generator encodes a fixed malicious domain; I3 is substring matching; console A6 replay is an animation; contest/pause/reauthorize in console are local visual actions; review and notification are local records; auto pause and LLM narrative are not called in the pipeline; Razorpay account capabilities and real test-mode operations are **unverified** (`checks.py:333-520`, `transaction_generator.py:833-860`, `console/app.js:403-473`, `main.py:257-305`, `layer4_evidence/actions.py:12-28`, `integrations/razorpay/client.py:91-104`). No formal protocol, legal or compliance status was verified.

## Baseline reproduced

| Run | Result | Interpretation |
|---|---|
| Safe tests | 93 passed, 2 deprecation warnings, 3.41 s pytest time | Unit/smoke coverage; no live provider calls. **Execution.** |
| Layer 1 full synthetic batch | 50,000 records; 44,542 pass, 5,458 fail; legitimate FP **4,496/48,500 = 9.27%**; 4,596 V8 failures | High simulated friction; full generated set, not frozen holdout. **Execution.** |
| Layer 2 frozen holdout, 9,931 rows / 302 attacks | AP **0.6111**, ROC-AUC 0.8674, precision 0.6719, recall 0.5695, TP 172 / FP 84 / TN 9,545 / FN 130; A6 0/69 | Reproduces published classifier metrics, not real-world fraud rates. **Execution.** |
| Layer 3 current local backend | TF-IDF, I1 threshold **0.0210**, A6 I1 46/69 recall 0.6667 and 46/46 precision; I4 3/69 recall | Does **not** reproduce saved sentence-transformer result (threshold 0.2705, I1 17/69). Backend is environment dependent. **Execution/code.** |
| Model regression gate with same model | Precision 0.6719367589, recall **0.5629139073** | Recall differs from Layer 2 evaluator's 0.5695 because feature extraction path differs. **Execution/code.** |
| Simple deterministic holdout rule | Amount > ceiling OR cumulative > limit OR agent type mismatch: TP 129, FP 0, FN 173, TN 9,629 | Synthetic shortcut diagnostic, not a deployable authenticated rule. **Execution.** |

Commands, environment, output isolation, warnings, hashes and microbenchmark limits are in [02_baseline_validation.md](02_baseline_validation.md). Layer 2 evaluator output went only to `/tmp/razor_layer2_audit`; Layer 3 to `/tmp/razor_layer3_audit.json`; Layer 1 batch to `/tmp/razor_layer1_audit.log`. The evidence-packet demo was skipped because it overwrites a user-modified result and writes SQLite; simulator and training were skipped to preserve frozen data/model; provider probe was skipped to avoid external state changes. **Execution/code.**

## Top weaknesses by domain

### Architecture and security

1. **Critical:** Layer 2 attack-only outcome is approved (`assembler.py:32-51`; direct execution).
2. **Critical:** No pre-payment enforcement, only a packet and disposition string (`pipeline.py:43-48`, `main.py:218-225`).
3. **Critical:** Caller supplies mandate, agent identity reference, spend/history and model vector (`pipeline.py:20-43`); authentication is a shared demo credential (`main.py:45-50`).
4. **High:** No atomic cumulative-spend reservation or concurrency boundary (`checks.py:477-520`).
5. **High:** Expiry is not compared with trusted time; V6 is simulated, and there is no signed approval/revocation/nonce binding (`checks.py:289-328,404-464`).
6. **High:** Tenant ID is absent from packet/review primary keys and fetches; audit packet replace and hash append are separate transactions (`layer4_evidence/store.py:20-69`).
7. **High:** Provider-changing console endpoints share demo auth, with no enforced test/live guard or durable idempotency (`main.py:312-334`, `client.py:55-83`).
8. **Medium:** Webhook has signature verification but no event dedupe, durable processing or reconciliation (`main.py:227-241`).

### ML and evaluation

1. A2/A3/A5 generator classes encode deterministic identity, ceiling and budget violations; A5 forcibly exceeds budget (`transaction_generator.py:351-382,405-421,846-860`). This inflates performance for an ML “behavioral” claim. **Code/execution.**
2. Full sessions contain `confirm_payment`, while a pre-payment gate cannot rely on that event (`features.py:29-40`; test fixture `tests/test_layer2.py:34-41`). **Code/inferred.**
3. Training has no development split; cost threshold is optimized on the frozen holdout and regression gate repeatedly uses it (`train.py:97-120`, `evaluate.py:158-165`, `scripts/check_layer2_regression.py:17-26`). **Code.**
4. Weighted LightGBM scores are uncalibrated; single-row missing features silently become zero; global importances are presented as per-case risk factors (`model.py:150-208`). **Code.**
5. Layer 3 backend/threshold varies by environment, current evaluation omits I2/I3 and combined verdict, and adversarial cases largely share obvious English markers (`detector.py:94-105`, `evaluate.py:83-95`, `tests/adversarial/test_injection_regression.py:5-12`). **Execution/code.**
6. No prospective, temporal, new-generator, merchant, genuine false-positive, uncertainty or calibrated cost study exists. **Code/inferred.**

### Practical adoption

The console uses fixed rows and fixed “value” counters, not a live case queue (`main.py:83-101,243-255`). Its escalation button requests an unsupported action (`console/app.js:319-323`, `main.py:261-266`), policy-change reason is discarded (`app.js:486-493`), and customer approval is absent. Provider capabilities are account restricted or at least not verified; no real merchant ingestion, trusted event stream, durable queue, backup or reconciliation exists. The frontend should be **retained and incrementally improved** for a focused pilot after backend contracts are real; a rewrite would not create missing workflows. **Code/inferred.**

## Fifteen highest-value upgrade candidates and order

1. Correct and test complete decision precedence.
2. Trusted canonical transaction ingestion.
3. User-approved structured intent contract.
4. Atomic cumulative-spend reservations.
5. Pre-payment risk gateway with bounded failure behavior.
6. Exact-transaction customer step-up and invalidation on change.
7. Verified provider adapters and explicit test/live mode isolation.
8. Durable webhook inbox, action outbox and reconciliation.
9. Server-side pre-decision feature extraction and schema parity.
10. Append-only, independently verifiable evidence.
11. Blinded adversarial evaluation laboratory with benign pairs.
12. Calibrated risk, decision cost and drift monitoring.
13. Merchant analyst case management.
14. Protocol-aware adapters after standards conformance verification.
15. Developer SDK and safe integration sandbox.

The first four are prerequisites. Validate provider and merchant contracts before the gateway/approval build (5–10). Build evaluation and cases (11–13) alongside a shadow pilot. Add protocol adapters and SDK (14–15) after canonical schema stabilizes. Detailed value, dependencies, complexity, simpler alternatives, solo feasibility, security implications and acceptance criteria are in [06_upgrade_candidates.md](06_upgrade_candidates.md). These are recommendations only; no upgrade was implemented.

## Unresolved assumptions and research

Verify current payment/agent protocols and exact delegation semantics, actual Razorpay account/product availability, merchant pre-payment hold/capture control, provider idempotency and webhook contract, legal/privacy duties, real fraud base rates and false-hold costs. Then measure deterministic versus ML incremental value on trustworthy pre-decision data, legitimate substitution ambiguity, multilingual/indirect injection robustness, calibrated thresholds and latency/operations. Research novelty and competitor claims require independent dated literature review; none is established here. Full question set: [07_research_questions.md](07_research_questions.md). **Unverified.**

## Audit file map and changes made

The only repository additions are [01_repository_audit.md](01_repository_audit.md), [02_baseline_validation.md](02_baseline_validation.md), [03_security_and_risk_audit.md](03_security_and_risk_audit.md), [04_ml_and_intent_audit.md](04_ml_and_intent_audit.md), [05_product_and_integration_audit.md](05_product_and_integration_audit.md), [06_upgrade_candidates.md](06_upgrade_candidates.md), [07_research_questions.md](07_research_questions.md), and this summary. Temporary diagnostics were isolated under `/tmp`; no existing artifact was overwritten. Critical code references: `main.py:218-255,312-334`, `pipeline.py:17-48`, `layer1_verifier/checks.py:333-520`, `layer2_detector/features.py:406-536`, `layer2_detector/model.py:131-208`, `layer3_intent/detector.py:94-196`, `layer3_intent/evaluate.py:31-95`, `layer4_evidence/assembler.py:32-69`, `layer4_evidence/store.py:12-81`, `integrations/razorpay/client.py:43-104`, `simulator/transaction_generator.py:833-860`, and `.github/workflows/quality.yml:12-25`.
