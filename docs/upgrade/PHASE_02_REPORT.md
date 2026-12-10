# Razor Phase 2 report

## Executive summary and source state

Phase 2 adds an internal Ed25519-signed native intent contract, server-side issuer-key trust registry, immutable contract revisions, persistent lifecycle, and deterministic action-scope checks. Verification reports cryptographic authenticity, lifecycle, identity and proposed scope separately. It always denies financial execution. Provider write routes remain disabled. The repository commit is `13eacdfd7c281d127f879432676c064ca8318372` on `main`, two commits ahead of `origin/main`.

Initial working tree held the uncommitted Phase 1 source, console, scripts and tests, both previously modified result JSON files, and untracked audit and Phase 1 docs. All were preserved. The Phase 1 documentation and code confirm the attack-to-approved fix and simulation-only decision object. This phase adds authorization files and targeted pipeline integration without replacing the legacy diagnostic flow.

## Reused components and architecture

The implementation reuses Pydantic 2 for strict schema validation, SQLite for local durability, the Phase 1 `DiagnosticDecision` for non-executable risk routing, and the existing pipeline/evidence store. `authorization/contracts.py` defines the signed content and proposed action. `authorization/registry.py` owns local trusted public keys, immutable envelopes and lifecycle state. The pipeline resolves a supplied contract reference through `AUTHORIZATION_DB`, scoped to its server-selected merchant/tenant. A failed contract check appends `AUTHORIZATION` to Layer 1 failed checks. A successful contract check does not erase any legacy Layer 1, Layer 2 or Layer 3 restriction.

Provisioning, registration, lookup, lifecycle transitions and verification are internal Python service methods. No trust-management HTTP route was added because the existing shared Basic credential cannot establish a privileged issuer administrator. The existing evaluation API remains diagnostic. The ordinary caller cannot create trust roots with a request field, select enforcement mode, or cause provider writes. An explicit contract reference can improve evidence but proposed transaction facts are still unverified caller claims. There is no provider binding to the exact proposed transaction.

## Native contract and monetary semantics

`razor-intent-v1` contains contract ID, revision, issuer and key IDs, tenant, principal, agent, audience, issued/not-before/expiry times, INR currency, transaction and cumulative limits, allowed and prohibited actions/categories, merchant and beneficiary allowlists, objective, exclusions, substitutions, soft preferences, confirmation triggers and an upstream evidence reference. The signer covers all fields. Unknown fields, unsupported versions or actions, invalid time windows, empty allowlists, wildcard entries, contradictory permissions and duplicate list items fail validation. The initial action type is `payment`. An empty prohibited list means no additional prohibition. There is no implicit allow-all. Objective and preference strings are signed context and never loosen hard limits. Quantity and unit-price limits are omitted because the existing transaction schema has no trustworthy canonical line-item facts.

New amounts are strict integers in INR paise with a supported range of 1 to 10^12. Floats, booleans, negative values, unsupported currencies and FX conversion are rejected. The legacy Layer 1 float mandate remains diagnostic only. The signed cumulative ceiling defines maximum authority. It does not establish remaining balance. Evidence always marks cumulative enforcement unresolved because there is no atomic spending ledger.

## Signing and trust roots

Ed25519 is provided by `cryptography>=44,<47`, installed locally as 46.0.7. The native envelope allows only `razor-ed25519-v1` and `Ed25519`. It signs deterministic UTF-8 compact JSON with sorted object keys, no NaN and Pydantic JSON-mode UTC timestamp encoding. The input domain is restricted by the versioned Pydantic schema. Raw envelope ingestion through `SignedContract.from_json` rejects duplicate JSON keys, invalid UTF-8, nonfinite constants and inputs above 16 KiB. SHA-256 of signed contract bytes is the stable digest. This is a native encoding, not an external JSON canonicalization standard or protocol adapter.

Trusted keys are provisioned only by a local internal method and scoped by tenant, issuer and key ID. Each record has public key, Ed25519 algorithm, activation, validity interval and irreversible revocation. The key is resolved from server-side SQLite during registration and every verification. Caller-supplied public keys are ignored by the pipeline and rejected as extra envelope fields. A signature proves a trusted issuer signed the contract contents. The local demo issuer is not proof of end-user approval. Production private keys and a privileged approval/issuance flow are outside this phase.

## Lifecycle, isolation and verification

SQLite stores keys, immutable envelope plus digest per `(tenant, contract_id, revision)`, and a current revision head. Exact registration retry is idempotent. Different content for an existing revision is rejected. First revision is one and subsequent revisions increment by one. Registering a new revision supersedes the prior active/suspended revision. Active can suspend or revoke. Suspended can reactivate or revoke. Revoked cannot reactivate. Superseded cannot become active. Expiry and not-before use an injected trusted clock at verification; an expired contract is restrictive without mutating its stored state. Key revocation overrides an otherwise valid stored signature. Tenant-qualified lookups and transitions prevent cross-tenant retrieval and changes through this interface.

`ProposedAction` requires reference, tenant, principal, agent, audience, action, currency, integer amount, merchant, beneficiary and categories. Verification reports signature, lifecycle, identity and scope results, failed constraints, timestamp, digest and issuer/key references. Unknown contract, missing facts and wrong scope restrict the result. The output calls matching scope `compatible_unverified_facts`, sets transaction-fact trust to `caller_supplied_unverified`, marks cumulative enforcement unresolved and sets execution permission false. `authorization_verified` means a valid signed registered contract is active and the caller-provided proposed fields match hard scope. It does not mean those fields or end-user consent were independently verified.

## Pipeline, API, evidence and compatibility

Legacy request payloads without `authorization_reference` keep their Phase 1 diagnostic behavior. With a reference, the server resolves the contract from `AUTHORIZATION_DB`. The tenant comes from the server-selected `merchant_id`, while the transaction's identity and order fields remain caller claims. Invalid or unavailable registration yields restrictive authorization evidence and fails Layer 1. Valid registration does not override a Layer 2 attack, Layer 3 flag or legacy mandatory failure. When the legacy amount or category disagrees with the new proposed action, authorization evidence is restrictive. The amount comparison uses decimal conversion to integer paise and grants no execution authority. The pipeline response and persisted packet include `authorization` with verification timestamp, digest, issuer/key, individual results, failed constraints, fact trust, cumulative availability and execution denial. No public registration, lifecycle or key-management API was exposed. The Phase 1 provider write endpoints continue to return HTTP 403.

The plain console still displays historical diagnostic examples. When an evidence packet contains authorization results, its detail panel shows contract reference, digest, signature/lifecycle/identity/scope checks, failed constraints, fact trust, cumulative state and execution denial. It does not perform registry management or claim a completed payment. Full signed receipts and independent evidence verification are later work.

## Offline demonstration and validation

Commands ran with `PYTHONDONTWRITEBYTECODE=1` and `PYTHON_DOTENV_DISABLED=1`. The demonstration used a generated ephemeral Ed25519 key and a temporary SQLite file, without provider access.

```text
.venv/bin/python scripts/demo_authorization.py
registered_digest=c0bbc2777bf0a803f686d9e259f3afd5d85945937b1331d782c22b5e367557ef
compatible_scope=True
incompatible_scope=False
modified_signature_rejected=True
revoked_restrictive=True
execution_authorized=False
```

The focused suite command `.venv/bin/python -m pytest tests/test_authorization.py -q -p no:cacheprovider` passed 43 tests, zero failures and zero skips. It covers schema and monetary rejection, signature and key substitution, duplicate raw JSON, lifecycle persistence and revisions, scope failures, conflicting legacy and proposed transaction facts, and pipeline interaction. The final complete safe suite command `.venv/bin/python -m pytest tests -q -p no:cacheprovider` passed 169 tests, zero failures and zero skips in 2.07 seconds. It emitted two existing joblib/NumPy deprecation warnings. A concurrent full-suite attempt had one Phase 1 in-process HTTP test time out at its five-second test deadline while another heavy focused run was active. The HTTP test deadline was raised to 30 seconds and the final suite ran alone with 169 passes. No provider operation occurred. No model evaluation or retraining was run.

## Protected artifacts and files changed

Before implementation, `sha256sum results/* simulator/data/*` recorded 15 hashes in `/tmp/razor-p2-before.sha256`. `sha256sum -c /tmp/razor-p2-before.sha256` reported all 15 `OK` during implementation, including the two user-modified JSON files, frozen split, model, dataset and historical metrics. Final verification appears below. No protected artifact was changed.

Added `authorization/__init__.py`, `contracts.py`, and `registry.py` for schema, signature and durable verification. Added `scripts/demo_authorization.py` and `tests/test_authorization.py` for the offline flow and security regressions. Updated `pipeline.py` to resolve and attach referenced authorization evidence while preserving Phase 1 restrictions. Updated `console/app.js` to render that evidence when present. Added a constrained `cryptography` requirement. Added this report, `ADR-002-native-authorization.md`, and `AUTHORIZATION_THREAT_MODEL.md`. Increased the Phase 1 in-process HTTP test timeout to remove resource-contention flakiness. All pre-existing Phase 1 changes and audit reports remain uncommitted as found.

## Remaining limits and Phase 3 prerequisites

The registry is a single-instance local SQLite implementation. It has no externally authenticated user approval, privileged remote issuer management, distributed trust synchronization, private-key management service, hardware key protection, or third-party protocol adapter. The signed contract cannot authenticate caller-supplied merchant, payee, cart, amount, principal or agent facts. The pipeline still runs legacy diagnostic Layer 1 checks against caller-supplied mandate fields. There is no cumulative spending reservation, payment gateway, executable permit or provider outcome. The console remains a demo. The authorization API is an internal Python interface rather than a public administrative API.

Phase 3 must preserve issuer and tenant binding, immutable signed revisions, current lifecycle checks, trusted server time and execution denial until a canonical authenticated transaction and provider-bound operation exist. An atomic minor-unit spending ledger must reserve against the signed ceiling under concurrency, use persistent idempotency and reconcile commit or release. The ledger must never accept caller-supplied remaining balance as authoritative. See `ADR-002-native-authorization.md` and `AUTHORIZATION_THREAT_MODEL.md` for the design and threats. AP2, ACP, UCP and provider artifacts have reserved conceptual space through the upstream evidence reference; no compliance or adapter is claimed.

The before-and-after SHA-256 manifest follows.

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

After validation, `node --check console/app.js`, `git diff --check`, and the protected hash check exited 0. The final tracked/untracked state follows. The result JSON modifications and Phase 1 files were present before Phase 2.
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
?? scripts/demo_authorization.py
?? tests/test_authorization.py
?? tests/test_phase1_decision.py
```
