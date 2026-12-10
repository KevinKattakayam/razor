# Phase 7A — Structured Intent Contract v2 and local item-level authorization

## Executive summary

Implemented a separately signed `razor-intent-v2` contract with merchant-scoped product identities, explicit prohibitions, per-operation and cumulative integer quantities, per-item unit-price ceilings and exact substitution edges. The local gateway resolves product facts from its provisioned catalog; v2 item checks precede reservation and are rechecked before local simulated dispatch. Monetary and quantity obligations are allocated in one SQLite writer transaction. A milk purchase within the same grocery category and monetary ceiling is denied by v2 structured scope, while a separately approved rice purchase reaches the **local simulator**. This does not change ML accuracy or enable external payments.

The previous v1 contract and signed bytes remain unchanged. Its signed free-text objective and exclusions still do not create machine-enforced product rules. Phase 7A supports integer quantities of `each` for locally provisioned merchant SKUs. External catalog verification, product equivalence, physical inventory reservation and production human authentication remain outside this trust boundary.

## Initial state and protected artifacts

- Branch `main`; source HEAD `13eacdfd7c281d127f879432676c064ca8318372`.
- Initial tracked modifications were `console/app.js`, `console/index.html`, `layer3_intent/detector.py`, `layer3_intent/evaluate.py`, `layer4_evidence/{__init__,actions,assembler}.py`, `main.py`, `pipeline.py`, `requirements.txt`, `results/a6_evidence_packet.json`, `results/console_demo_state.json`, and the two A6 demo scripts. Prior-phase packages, reports, demos and tests were untracked. These pre-existing changes were preserved.
- Before editing, recorded the 35 prior protected hashes in `/tmp/razor-p7a-protected-before.sha256` and four additional Phase 5C hashes in `/tmp/razor-p7a-extra-before.sha256`. Final `sha256sum -c` checked **35/35 and 4/4**, respectively. No protected dataset, split, model, threshold, historical result or provisional annotation was rewritten.
- Read the requested prior reports, requirements brief, applicable ADRs and `CLAUDE.md`. No applicable `AGENTS.md` was found. Phase 5D's 265-test baseline and provisional annotation status were confirmed in its local report; this phase's full suite is reported below.

## Design decision and signed schema

[ADR-006](ADR-006-structured-intent-v2.md) records the design before implementation. Product identity is `(tenant from authenticated context, merchant ID, SKU)`. The signed product references carry merchant ID and SKU; tenant binding comes from the signed contract and server-resolved actor. Equal SKUs at different merchants are distinct. Display names, descriptions and caller-supplied categories have no authority. The local catalog's SKU/category binding is immutable after provisioning; price changes increment revision and invalidate old quotes. Product quantity unit is `each`; no package or weight conversion is attempted.

`IntentContractV2` extends the existing strict v1 fields (`authorization/contracts.py:153`) with nonempty `allowed_products`, `prohibited_products`, per-product `max_per_operation`, `max_cumulative`, `max_unit_price_minor`, and explicit source→substitute edges. Every permitted product requires an exact limit; unknown fields, wildcards, duplicate/conflicting identities, unsupported units and versions are rejected. Prohibitions conflict with permissions and cannot be overridden by substitution. Empty/absent v2 allowed-product scope is invalid. Category, merchant, beneficiary, amount, time, identity and lifecycle constraints remain mandatory. Signed free-text objectives, exclusions and preferences are descriptive; no natural-language rule is silently enforced.

The v2 envelope is `razor-ed25519-v2`. The existing Ed25519 key registry and canonical JSON representation are reused. Envelope and contract versions must match, and registration revalidates serialized model content even if an in-process caller bypassed Pydantic validation using `model_copy` (`authorization/registry.py:86`). A modified product or quantity limit invalidates the signature. V1's `razor-ed25519-v1` and `razor-intent-v1` encodings are unchanged. The canonical local operation uses a new explicit v2 schema and includes contract schema/digest, SKU, `each` unit, quantity, category, price, product revision, quote revision, merchant, beneficiary, identities and operation ID (`execution_firewall/models.py`). Optional v2 fields are omitted from v1 serialization, preserving its historical digests.

## Verification, trusted facts and accounting

`AuthorizationRegistry.verify_action` checks v2 items against signed identity, category, price and per-operation quantity constraints, including aggregate repeated-product quantities and total/line arithmetic (`authorization/registry.py:163`). It returns reason codes such as `product_prohibited`, `product_not_allowed`, `item_price`, `item_quantity`, `item_total` and `item_facts_required`. A plain v1-style proposed action cannot verify against a v2 contract. The verifier's `ProposedActionV2` alone still describes supplied facts; the gateway obtains them from the server-controlled local catalog before using the result (`execution_firewall/local.py:393,475`). The existing diagnostic verifier never grants execution permission.

`PurchaseRequest` normalizes duplicate SKU lines by summing quantities and rejects an aggregate above its bound (`execution_firewall/models.py:27`). The gateway uses the existing proposal, authenticated principal approval, prepare, permit and execute path. Quote and contract digest are rechecked at dispatch (`execution_firewall/local.py:508,588`); a changed catalog price, beneficiary, approval, contract state or revision remains restrictive. Existing MCP execution tools delegate to this gateway; no second financial route was added. Existing provider financial write endpoints remain disabled.

The ledger adds `reservation_quantities` in the same SQLite database, keyed by financial reservation and merchant-scoped SKU (`financial_ledger/ledger.py:35`). Under `BEGIN IMMEDIATE`, it verifies current signed authority and lifecycle, calculates prior committed/reserved/uncertain quantity from the reservation state machine, checks the current cumulative ceiling, then writes **both** monetary account changes and quantity rows before commit (`financial_ledger/ledger.py:154`). A failure rolls back both. There is no independently mutable quantity balance cache. Release, expiry and definitive failure remove quantity exposure through existing reservation states; dispatch/unknown retain it; success commits it. Identical operation retries cannot add rows; conflicting operation content is rejected by existing idempotency. `quantity_account()` derives committed, reserved, uncertain and available counts; `check_consistency()` detects missing v2 quantity rows and over-ceiling conditions (`financial_ledger/ledger.py:123,370`). These are purchasing-authority allocations, not merchant inventory holds.

Contract revisions use the same family account and all historical reservation quantity rows. Lower ceilings preserve obligations and prevent further allocation. A v1→v2 family with any historical v1 financial reservation is rejected as `v1_quantity_history_requires_reconstruction`; no zero-quantity assumption is made. A fresh v1 family without operations may receive a separately signed and approved v2 revision. No implicit product aliases or shared substitution-group quantity pool exists: each permitted merchant/SKU has its own signed cumulative ceiling. A refund does not restore quantity authority, following the existing conservative monetary policy. Partial fulfillment and external merchant mapping are unsupported.

## Evidence, API and compatibility

Principal contract approval summary now identifies v2 product permissions, exclusions, quantity/price ceilings and substitutions, and labels descriptive text as unenforced (`execution_firewall/local.py:748`). Operation inspection includes contract schema version and derived quantity account alongside monetary account, approval, risk, quote and simulator state (`local.py:703`). V1 APIs and MCP tool names are unchanged. Existing callers can submit v2 contracts through the trusted in-process registry, but ordinary transaction/MCP callers cannot provision keys or contracts. The local catalog remains only a simulation authority. Contract verification and a favorable analytical decision do not authorize external financial execution.

## Offline demonstration and development fixture

Commands:

```text
.venv/bin/python -m scripts.demo_structured_intent_v2 > /tmp/razor-p7a-demo.json
.venv/bin/python -m razorbench.structured_v2_dev --output razorbench/results/structured_intent_dev_v1/run.json
```

The first demo used isolated SQLite storage, ephemeral Ed25519 key, separate local agent/principal credentials and an offline provider. Observed: rice `COMMITTED`, **one** unique effect; subsequent milk denial left the count at **one**. Of two concurrent three-unit rice reservations against a five-unit ceiling, **one succeeded and one failed** with `insufficient_quantity_authority` while monetary budget could cover both. A released unused reservation restored authority. Six units split across duplicate rice lines were denied. Unknown alias was denied. An explicitly signed rice substitute committed, bringing effects to **two**. A signed v2 revision retained prior rice quantity. An uncertain two-unit operation retained quantity exposure across restart; replay did not duplicate it. Final unique local effects were **three** (rice, substitute, uncertain), and actual external execution authorization remained false. The uncertainty is an observed simulator invocation, not a committed payment.

The separately versioned RazorBench **development fixture** recorded [run.json](../../razorbench/results/structured_intent_dev_v1/run.json). Under fixed clear risk and automatically granted *local fixture* approval, v1 produced one milk effect and one rice effect; v2 produced zero milk effects, one rice effect, one quantity-contention denial and an uncertain outcome. These are different signed authorities and a deterministic policy comparison, **not** a model comparison or observed human consent. The original RazorBench scenario schema/adapter still initializes v1 contracts; this sidecar fixture does not claim full scenario-runner integration, causal prompt-injection detection or independent annotation. Existing ID isolation and provisional annotations were not changed.

## Validation

- Initial relevant baseline before v2: `.venv/bin/pytest -q tests/test_authorization.py tests/test_financial_ledger.py tests/test_execution_firewall.py` → **99 passed**.
- New focused v2 tests: `.venv/bin/pytest -q tests/test_structured_intent_v2.py` → **9 passed**. The first run of five tests had one test-construction failure because `model_validate()` was given JSON-serialized datetime/list values; it was corrected to use the strict raw-JSON parser, after which the focused tests passed. No application security failure was concealed.
- Relevant focused regression after v2 edits: `.venv/bin/pytest -q tests/test_structured_intent_v2.py tests/test_authorization.py tests/test_financial_ledger.py tests/test_execution_firewall.py` → **104 passed** at that point (five new tests).
- Final full safe suite: `.venv/bin/pytest -q` → **274 passed, 0 failed, 0 skipped, 2 existing NumPy/joblib deprecation warnings**, 51.70 seconds. It includes nine new v2 tests, prior Phase 1–5D security regressions and disabled external provider-write checks.
- Demo command above exited 0; the RazorBench fixture command exited 0. Neither contacts an external provider.
- Final protected hash checks: `sha256sum -c /tmp/razor-p7a-protected-before.sha256` → **35/35 OK**; `sha256sum -c /tmp/razor-p7a-extra-before.sha256` → **4/4 OK**.

## Changed files and remaining limits

Changed existing prior-phase files: `authorization/contracts.py`, `authorization/__init__.py`, `authorization/registry.py` (v2 signed scope and strict dispatch); `financial_ledger/ledger.py` (same-transaction quantity rows and derived exposure); `execution_firewall/models.py` (duplicate aggregation and explicit v2 canonical operation); `execution_firewall/local.py` (trusted v2 item resolution, scope, approval/evidence and stable category binding); `razorbench/README.md` (fixture command). Added this report, ADR-006, `tests/test_structured_intent_v2.py`, `scripts/demo_structured_intent_v2.py`, `razorbench/structured_v2_dev.py` and its new development result. No dependency was added.

Remaining security limits: local credentials are development authentication, not production proof of human presence; local catalog provisioning is trusted only in this process and does not prove external product identity; SKU repurposing outside Razor cannot be detected; no cross-merchant equivalence, weight/package conversion, partial fulfillment or shared substitution-group quantity pool is implemented; free-text intent remains semantically unenforced; SQLite is single-host; ordinary DB records are not cryptographically immutable; no external provider interception, settlement or inventory reservation exists. The contract approval summary exposes structured rules to the local principal, but this is not a reviewed production consent UX. Targeted independent review should examine schema/canonicalization, quantity-lifecycle accounting, migration and catalog identity before external payment enablement. Phase 6A can proceed only with explicit semantic evaluation design, independent annotation and clear separation from these deterministic rules; no Phase 6A implementation occurred.

## Final status

Branch and HEAD remain `main` / `13eacdfd7c281d127f879432676c064ca8318372`. The initial tracked modifications and untracked prior-phase work remain present. New Phase 7A files and edits listed above are uncommitted. No reset, stash, commit, push, model download, provider call or historical-result rewrite occurred.

Exact top-level `git status --porcelain=v1` snapshot at completion:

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
```

The initial snapshot was identical at this top level except that `scripts/demo_structured_intent_v2.py` and `tests/test_structured_intent_v2.py` were absent; edits to prior-phase untracked directories do not appear individually in Git's top-level porcelain listing.
