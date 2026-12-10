# Razor Phase 4A report

## 1. Executive summary

Phase 4A implements a **controlled local financial execution firewall**. A separately authenticated agent proposes references; a server-controlled local catalog resolves prices, payee and categories; a separately authenticated principal approves the signed contract and then the exact operation; the gateway verifies authority and risk, reserves the signed budget, consumes one-time approval and permit state, and invokes an isolated persistent simulated provider. Denials are observed as zero additional simulated provider invocations. No real or sandbox payment provider is contacted, and all existing external financial write routes remain disabled. The local risk evaluator is an explicit test fixture; absent an injected trusted evaluator, the gateway fails closed.

## 2. Initial source state and protected artifacts

Initial source commit `13eacdfd7c281d127f879432676c064ca8318372`, branch `main`, two commits ahead of `origin/main`. At start, the working tree contained the uncommitted Phase 1–3 source/docs/tests, plus the two pre-existing user modifications `results/a6_evidence_packet.json` and `results/console_demo_state.json`. No existing work was reset, stashed, overwritten or committed. Before implementation, `sha256sum results/* simulator/data/* > /tmp/razor-p4a-before.sha256` recorded all 15 protected artifacts. The Phase 1–3 reports and relevant code confirmed diagnostic execution denial, local Ed25519 registry, and 197 Phase 3 tests with two pre-existing dependency warnings. The audit summary was used as a navigation guide. No historical model, split, data, threshold or result was touched.

Initial `git status --short --branch`:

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
 M requirements.txt
 M results/a6_evidence_packet.json
 M results/console_demo_state.json
 M scripts/demo_a6_catch.py
 M scripts/demo_a6_evidence_packet.py
?? authorization/
?? docs/upgrade/
?? docs/upgrade_audit/
?? financial_ledger/
?? scripts/demo_authorization.py
?? scripts/demo_financial_ledger.py
?? tests/test_authorization.py
?? tests/test_financial_ledger.py
?? tests/test_phase1_decision.py
```

## 3. Components reused

The kernel reuses `AuthorizationRegistry` for signed contract, key and lifecycle checks; `ProposedAction` and strict integer INR paise; `FinancialLedger` for atomic reservations, exposure buckets, operation idempotency and simulated reconciliation; and `layer4_evidence.assembler.decide` for authoritative risk precedence. Existing diagnostic `pipeline.py` and provider write routes retain their non-executable behavior. SQLite remains the single-host store. The Phase 2 canonical JSON function is reused for the versioned operation and digest.

## 4. Trust model and role separation

```mermaid
flowchart LR
  A[Agent credential] --> G[Local gateway]
  P[Principal credential] --> AP[Approval registry]
  I[Locally provisioned issuer key] --> AR[Signed contract registry]
  C[Locally provisioned merchant catalog] --> Q[Canonical quote]
  G --> AR
  G --> AP
  G --> Q
  G --> L[Atomic ledger]
  G --> SP[Isolated simulated provider]
  SP --> R[Local reconciliation]
  R --> L
  D[Legacy diagnostic caller] --> DX[Diagnostic evaluation only]
```

`LocalIdentityStore` stores scrypt-hashed, salted local development credentials and a database role. Principal and agent use separate credentials; the agent record binds to one principal. Issuer, catalog, gateway and reconciliation roles are distinguished conceptually, but issuer key and catalog provisioning remain trusted local Python setup, not remote administrative APIs. The gateway alone has a process-local simulator capability. The simulated provider and recovery service are local trusted fixtures. Evidence inspection requires the authenticated agent for its own operation or the principal for its own approval. An issuer signature does not prove user consent. A development credential does not prove a human was present. Host, process and SQLite compromise are outside the demonstrated enforcement boundary.

## 5. Approval implementation

`local_approvals` persists contract and transaction approval records with tenant, principal, agent, contract family/revision/digest, optional operation digest, unique challenge ID, creation/expiry and lifecycle. An agent can request a challenge but cannot approve it. Only a separately authenticated matching principal can approve or reject. The principal can inspect the contract constraints or the resolved transaction summary; HTTP approval requires echoing the displayed bound digest, and a mismatch fails. The principal can revoke pending or approved records. A contract approval is reusable within its bounded lifetime; exact transaction approval is consumed once at dispatch. The transaction approval cannot be reused with a changed operation digest, contract digest or revision. Cancellation or expiration before dispatch is restrictive. States survive process restart. Raw credentials and private signing keys are not stored in approval/evidence records. The local mechanism is not production user-consent issuance or strong human authentication.

## 6. Trusted transaction facts and canonical operation

`PurchaseRequest` accepts only contract reference, stable operation ID, merchant ID, payment action and SKU/quantity pairs. Unknown fields such as caller price, beneficiary, currency, total or verification flag fail strict parsing. Duplicate JSON keys and oversized/invalid JSON fail. `LocalCatalog` supplies a tenant-scoped merchant beneficiary and INR products with category, integer price and revision. The server calculates total with overflow bounds; fees and taxes are exactly zero for this v1 workflow. Missing merchant/product, unsupported currency, invalid or duplicate quantities and signed-scope conflicts fail. Catalog updates increment revisions. Provenance is labeled `server_local_catalog` / `local_fixture_only`; no claim is made about external merchant verification.

`CanonicalOperation` version `razor-local-operation-v1` covers tenant, principal, agent, audience, contract family/revision/digest, merchant, beneficiary, action, SKU-sorted line items, quantities, unit prices, product revisions, zero fees/taxes, integer total, INR, quote revision, signed objective, expiry and operation ID. Phase 2's deterministic UTF-8 JSON encoding and SHA-256 produce one operation digest used for approval, reservation, permit and simulated provider invocation. Any financially relevant change changes the digest. At final dispatch the catalog is resolved again under the writer transaction; price, category, payee or revision changes deny the old operation. This new digest supersedes the Phase 3 diagnostic-only action digest for the controlled local path; Phase 3's prior Python simulation API remains non-executable.

## 7. Gateway and execution state

The agent authenticates on every service/API request. The gateway checks an active signed contract and key, signed identity/scope, principal contract approval, authoritative quote, exact transaction approval and an injected risk evaluator before calling `FinancialLedger.reserve` with the canonical operation digest. The risk evaluator is supplied only by trusted local application construction; the default is unavailable and restrictive. The demonstration fixture returns a clear low-risk result; it is **not** a trained ML assessment. The authoritative Phase 1 `decide` function still turns Layer 2 attack, Layer 3 flag and unavailable evidence into restrictive decisions. No external caller may submit a favorable risk verdict through the local API.

| Operation state | Meaning | Next supported state |
|---|---|---|
| `PROPOSED` | Canonical local facts persisted; transaction approval may be pending | `PREPARED` after approval, risk and reservation |
| `PREPARED` | Exact approval and reservation present; no provider write | `DISPATCH_PENDING` after final atomic checks |
| `DISPATCH_PENDING` | Approval/permit consumed and exposure uncertain before possible invocation | `OUTCOME_UNKNOWN`, `COMMITTED`, `FAILED` through local provider observation |
| `OUTCOME_UNKNOWN` | Simulated provider state unresolved; exposure retained | `COMMITTED` or `FAILED` after local reconciliation |
| `COMMITTED`, `FAILED` | Reconciled local terminal result | No new dispatch; retries return existing state |

Denied attempts leave the operation in its prior state with a persisted reason and attempt row; they never invoke the provider. Inspection exposes risk disposition, authorization status at reservation, approval/reservation/permit references, quote source and revision, reconciliation state, whether a provider attempt was possible, whether a simulator row verifies invocation, the simulator outcome and the current exposure. These are ordinary mutable local records, not signed receipts. A local permit is created and marked consumed in the same transaction as approval consumption and `RESERVED → DISPATCH_PENDING` accounting. It contains operation, contract, principal, agent, tenant, reservation, approval, purpose, nonce and expiry. It is server-side and never exposed as a reusable agent credential. `actual_external_execution_authorized` remains false even after simulated success.

## 8. Race conditions and linearization

The **local dispatch linearization point** is the `BEGIN IMMEDIATE` transaction that rechecks contract head, key and lifecycle, exact contract and transaction approval, current catalog quote, operation and reservation expiry, amount and digest, then consumes approval/permit and persists dispatch intent. Revocation, catalog change, approval cancellation and reservation release on the same SQLite file serialize against that transaction. A change committed before the point denies dispatch; a change after it cannot reverse a possible provider action. Risk evaluation finishes immediately before the lock and must return an approved disposition; model state changing between that evaluation and the transaction is not atomically controlled in this local fixture. No database lock spans the provider call. The local catalog and authorization registry use the same database file. A crash between reserve and linking the operation can leave an undispatched reservation until expiry; it cannot cause an unapproved provider call. A crash after `DISPATCH_PENDING` retains uncertain exposure.

## 9. Simulated provider, idempotency and recovery

`SimulatedProvider` has no network or credential path. It persists one row per tenant/provider operation reference and exact operation digest, amount and currency. The gateway's capability is process-local; ordinary HTTP routes cannot invoke the provider directly. Supported local outcomes are success, definitive failure and unknown. The provider records one invocation for a stable reference; repeated gateway calls do not call it again. This is local at-most-once behavior, not distributed exactly-once payment delivery. Recovery queries the provider's persistent local row and never resends a payment. No row leaves `DISPATCH_PENDING` and exposure uncertain; a row after a crash can be reconciled on restart. Unknown results retain exposure until a trusted local fixture resolves them. Phase 3 event IDs and amount/currency/digest checks prevent duplicate or conflicting accounting effects. Arbitrary external callers have no reconciliation route.

## 10. API and console

The opt-in `/v1/local/` API exposes contract approval request, operation proposal, transaction approval request, principal approval decision/revocation, prepare, execute, and read-only operation/approval inspection. Its HTTP Basic username is `tenant/subject`; the password is a separately provisioned local credential. Principal HTTP decisions require an `expected_digest` matching the approval record. Routes are disabled unless `RAZOR_ENABLE_LOCAL_SIMULATION=1` and `RAZOR_LOCAL_FIREWALL_DB` is configured, the environment is non-production and the client is loopback. They never provision identities, issuers, catalog entries or provider outcomes. Browser cookie authentication was not introduced. The console has a minimal read-only local operation inspector that asks for an agent credential for one request, clears the password field, and displays pending, reserved, denied, uncertain and reconciled states without claiming external execution. It does not approve or execute operations. The old diagnostic routes and Razorpay write routes remain unchanged and non-executable.

## 11. Offline demonstration and prevention evidence

Command: `PYTHONDONTWRITEBYTECODE=1 PYTHON_DOTENV_DISABLED=1 .venv/bin/python scripts/demo_execution_firewall.py` (exit 0). It uses generated ephemeral keys and credentials, isolated temporary SQLite, INR 10,000 cumulative and INR 6,000 per-transaction authority. Scenario A authenticates both roles, signs and approves a contract, resolves catalog facts, approves an exact operation, reserves, invokes and reconciles a simulated INR 6,000 success. Scenarios B–F each add **zero** simulated provider invocations: agent self-approval, changed price after approval, cumulative overspend, replay, and pre-dispatch revocation. Scenario G adds one invocation with unknown outcome, retains INR 4,000 exposure, then reconciles on restart without another invocation. Scenario H rejects diagnostic credentials with zero additional invocations. Total unique simulated provider invocations: **2** (A and G). Ledger consistency errors: **0**. Actual external provider invocations: **0**. The demo proves prevention only at the supported local gateway-to-simulator boundary.

## 12. Tests and regression

Focused Phase 4A tests cover separate authentication, approval identity and binding, local catalog facts and changing quotes, strict request rejection, risk holds, budget, revocation, key invalidity, approval cancellation, reservation release, concurrent execution, provider failure/uncertainty, crash before/after possible dispatch, restart recovery, digest mutation, local API isolation and replay. The first API-focused integration attempt returned HTTP 401 because a colon in the proposed Basic username was interpreted as the Basic password delimiter; the username format changed to `tenant/subject`. A second attempt exposed strict Python tuple validation on incoming JSON arrays; the API now uses the Phase 2 strict JSON parser before validating the purchase. The corrected focused tests pass. Prior Phase 1–3 tests are retained; none were removed or weakened. No external provider operation is performed in the test suite.

## 13. Protected artifacts and files changed

The 15-file SHA-256 manifest at `/tmp/razor-p4a-before.sha256` is checked again after implementation. New files: `execution_firewall/__init__.py`, `models.py`, `local.py`, `api.py`; `scripts/demo_execution_firewall.py`; `tests/test_execution_firewall.py`; this report and `ADR-004-local-execution-kernel.md`. Updated `financial_ledger/ledger.py` to accept the canonical operation digest and perform an accounting transition inside the gateway's writer transaction; `main.py` to mount opt-in local routes with separate authentication; `console/index.html` and `console/app.js` for a read-only local state inspector. Existing reports, models, frozen data and user-modified results are preserved.

Before-and-after matching SHA-256 manifest:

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

## 14. Remaining limitations and Phase 4B prerequisites

This is a single-host local development kernel. Principal credentials are not production identity or proof of presence. An agent with host/process/database control can bypass Python-level boundaries. The local catalog is not externally verified, and the risk source used by the demo is a declared fixture rather than production feature extraction or model inference. SQLite records are mutable and not independently signed; backups, restoration, multi-host operation, distributed locks and adversarial load are unvalidated. There is no real payment provider interception, no provider idempotency or webhook authenticity contract, no external settlement, refund or chargeback handling, and no legal/compliance certification. The local API uses Basic credentials and is deliberately loopback-only and disabled in production; a production customer approval channel requires stronger independent authentication, challenge presentation and anti-phishing/CSRF design. A declined final check may leave a safe undispatched reservation until expiry. Pending operations with no provider record retain exposure for manual resolution. The simulator capability does not provide isolation against arbitrary code executing in the same process.

Targeted independent review is required before external provider integration: role and secret provisioning, human approval semantics, canonicalization and quote provenance, revocation/approval races, SQLite transaction and crash boundaries, permit scope, provider adapter confinement, event authenticity, reconciliation and evidence tamper resistance. Phase 4B can add MCP tool and definition integrity/provenance **without** widening execution authority. It must preserve the exact operation digest, independent principal approval, restrictive risk precedence, single-use permit and no external payment write policy until a separately reviewed integration phase. No Phase 4B functionality is implemented here.

## 15. Final validation and Git status

Final focused command: `PYTHONDONTWRITEBYTECODE=1 PYTHON_DOTENV_DISABLED=1 .venv/bin/python -m pytest tests/test_execution_firewall.py -q -p no:cacheprovider` — **28 passed, 0 failed, 0 skipped**, 16.42 seconds. Final safe full-suite command: `PYTHONDONTWRITEBYTECODE=1 PYTHON_DOTENV_DISABLED=1 .venv/bin/python -m pytest tests -q -p no:cacheprovider` — **225 passed, 0 failed, 0 skipped**, 21.12 seconds, two existing joblib/NumPy deprecation warnings. The offline demo command exited 0 and printed two unique simulated provider invocations, zero additions for all denied/replayed scenarios, zero ledger consistency errors and `actual_external_execution_authorized=False`. `node --check console/app.js` and `git diff --check` exited 0. `sha256sum -c /tmp/razor-p4a-before.sha256` reported **15/15 OK**, including both pre-existing user-modified result JSON files.

Final working tree remains on `main...origin/main [ahead 2]` at `13eacdfd7c281d127f879432676c064ca8318372`. Pre-existing Phase 1–3 tracked changes remain in `console/`, Layer 3, Layer 4, `main.py`, `pipeline.py`, `requirements.txt`, demo scripts and the two user-modified result files. Untracked directories include prior `authorization/`, `financial_ledger/`, `docs/upgrade/`, `docs/upgrade_audit/`, prior scripts/tests, and new `execution_firewall/`, `scripts/demo_execution_firewall.py`, `tests/test_execution_firewall.py`. No commit or push was made.

Final `git status --short --branch` also includes:

```text
?? execution_firewall/
?? scripts/demo_execution_firewall.py
?? tests/test_execution_firewall.py
```
