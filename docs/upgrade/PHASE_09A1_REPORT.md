# Phase 9A.1 — Native invoice payments and safe reservation recovery

## 1. Executive summary

Implemented native SUPPLIER_INVOICE_PAYMENT execution inside the existing local
financial gateway. It has a versioned operation without product/cart fields,
explicit v3 signed authority, trusted local supplier/beneficiary and invoice
records, immutable evidence/approval bindings, atomic budget/invoice allocation,
single-use dispatch authorization and actual persisted simulator outcomes.
Catalog purchases retain their v1/v2 semantics and signature encodings.

Safe authenticated maintenance now releases only proven undispatched reservations,
including historical orphans left by the old split prepare sequence. New preparation
commits all allocations and PREPARED atomically. Uncertain outcomes stay allocated
until reconciliation. No external payment write or additional AI enforcement,
model installation, training or Phase 9A.2 implementation occurred.

## 2. Native architecture and supported types

[Financial operation schema](../../execution_firewall/financial_operation_schema_v3.json)
represents original PURCHASE v1/v2 (identified by their unchanged schema versions)
and native SUPPLIER_INVOICE_PAYMENT v3. The native operation includes operation ID
and tenant-scoped idempotency, tenant/principal/agent/audience, signed contract
reference/revision/digest, supplier/beneficiary, exact synthetic destination and
source revision, obligation ID/revision, invoice reference, integer INR amount,
exact purpose, creation and expiry. Snapshot digest is bound separately after
operation hashing, avoiding a circular dependency.

BENEFICIARY_TRANSFER, UTILITY_BILL_PAYMENT, CORPORATE_EXPENSE and
EMPLOYEE_REIMBURSEMENT are explicitly unsupported; unknown schemas/types and caller
amount/destination/evidence-policy overrides are rejected. No enum is described as
execution support. Only INR and full invoice settlement are supported.

[ADR 009](ADR-009-native-invoice-lifecycle.md) records the integration decisions.
`LocalFirewall.propose_invoice` is a new authenticated Python developer method;
prepare/execute/approval/reconciliation remain the same existing gateway methods.
No additional financial executor, anonymous API or MCP privilege was added.

## 3. Banking authorization semantics

`BankingContract` uses `razor-banking-authority-v3` with Ed25519 envelope v3. It signs
allowed native operation type, exact suppliers, stable obligation IDs, approved
purpose strings and destination tuples (beneficiary ID, synthetic destination,
source revision), per-operation/cumulative INR limits, identities, validity and
mandatory evidence/principal approval. Exact purpose comparison is a typed scope
check; descriptive objective text or neural output does not create authority.

Original v1/v2 signing bytes remain unchanged. Strict envelope/schema matching
rejects version confusion. Banking and purchase families cannot replace one
another by registering a new revision; use newly signed banking authority under
its own contract family. Existing v1→v2 purchase upgrade rules remain intact.
A destination update, including an identical-value new revision, requires explicit
newly signed destination-revision permission and fresh approvals. A principal
confirmation cannot override a failed signature, lifecycle or banking-scope check.

## 4. Beneficiary registry and trusted sources

Reused Phase 8A.1 authentication, record-specific source grants, versioned
`financial_records`, immutable triggers, server availability timestamps and digests.
New `financial_beneficiary` records associate stable beneficiary ID and supplier
with the current synthetic destination. New `supplier_invoice` records establish
invoice facts. Only separately provisioned financial_source credentials with the
matching field grant may ingest each kind. Agent/principal approval credentials
cannot introduce either record. An invoice source cannot redefine a beneficiary
by embedding different account instructions.

Local source identity/grants are fixture authority, not verified external bank
ownership. Verification remains trusted host provisioning and authenticated local
ingestion. No real account data, external bank APIs or remote ingestion were used.
Historical source revisions and approved snapshots remain available.

## 5. Obligation identity and lifecycle

Persistent `invoice_identities` binds `(tenant, principal, supplier, invoice_ref)`
to one stable obligation ID. Supplier/reference cannot be renamed on revision, and
a second obligation ID cannot alias the same scoped invoice reference. Reference
strings are not assumed globally unique.

`invoice_allocations` references original `financial_reservations`; it stores no
parallel balances. Views derive reserved, uncertain and settled amounts from those
reservation states, with outstanding/available amounts computed exactly in minor
units. OPEN, RESERVED, OUTCOME_UNCERTAIN, SETTLED, CANCELLED and DISPUTED states are
reported with source revision/status/validity. Source ineligibility is enforced
independently of a financial exposure state: cancelling a source does not erase
already reserved/uncertain money.

Partial payments and top-ups are unsupported. The caller cannot choose an amount;
full current invoice amount is resolved server-side. Any reserved, potentially
dispatched, uncertain or committed allocation prevents another payment against
that obligation across operation IDs/contracts. Definitive simulated failure or
proven undispatched release permits a fresh full-payment operation. Changing a
settled source revision does not reset settled identity or reopen payment authority.

## 6. Atomic budget and obligation allocation

Refactored the existing ledger reserve implementation into
`reserve_in_transaction`, shared by the original wrapper and gateway. Gateway
prepare performs signature/scope/current revision/approval/snapshot checks,
monetary reservation, native invoice allocation or original product quantity
allocation, reservation→snapshot binding and PREPARED in one BEGIN IMMEDIATE
transaction. All writers use the existing SQLite file. Competing invoice allocations
serialize; one full allocation consumes eligibility, and a second fails.

Injected allocation failure after budget work rolled back budget account creation,
monetary reservation, invoice allocation and PREPARED, leaving zero inconsistent
financial state. Original quantity accounting remains derived from the same
reservation states. There is no disconnected second financial ledger.

## 7. Evidence binding and dispatch authorization

[Native snapshot schema](../../execution_firewall/native_snapshot_schema_v1.json)
contains the strict native operation, digest, policy version, server creation time
and both source revisions/documents/digests/availability and identities. Sources
must match tenant/principal, record type and digest. The operation digest is computed
first; approval/reservation/permit bindings then reference the snapshot digest.
Original purchase snapshots are preserved unchanged.

Dispatch rechecks the same signed authority, active contract/head/key, exact
operation, current destination and invoice facts/revisions, source freshness,
principal approval, monetary reservation and evidence bindings inside the existing
writer transaction. A final expiry guard rejects authority/evidence that expires
while those checks run; its regression advances the clock after reservation
verification and confirms no permit/effect is produced.

The local linearization point remains the commit consuming approval/permit and
moving reservation/operation to DISPATCH_PENDING. Source updates before this point
make stale operations ineligible. Updates afterward cannot undo authorized dispatch.
No database lock spans simulator/provider I/O. The simulator receives and validates
the canonical native payload and snapshot digest and persists a unique correlation
identity alongside its existing operation/outcome row. No local transaction is
claimed to make an external provider effect atomic.

## 8. Safe undispatched recovery

`LocalFirewall.recover_undispatched` authenticates the matching principal and scans
1..500 PROPOSED/PREPARED operations with a stable operation-ID pagination cursor.
An explicit principal cancellation is supported. Fresh eligible operations and
new proposals awaiting approval are retained; time alone never proves failure.

Under BEGIN IMMEDIATE it rechecks canonical operation/scope, reservation identity,
state and provider reference. Any local permit identity/row, simulator operation,
inconsistent identity, mismatched reservation or potentially dispatched state
prevents release. The original design consumes permits at creation; there are no
outstanding reusable permits to recycle. Any permit presence is conservative
possible-dispatch evidence.

For a proven undispatched stale/expired/revoked operation, expired reservation or
explicit principal cancellation, the same transaction transitions RESERVED to
RELEASED, releases derived invoice/quantity exposure, revokes transaction approval,
cancels the operation and emits immutable recovery plus journal/history events.
Orphans are found through the reservation's operation ID even if the local operation
never received its reservation_id. Repeat recovery is idempotent. A reconstructed
gateway retains the release and cannot replay financial execution.

DISPATCH_PENDING, DISPATCHED, OUTCOME_UNKNOWN and terminal dispatched states are
never released by this routine. It is explicit maintenance, not a background worker.
See [usage and lifecycle guide](../../execution_firewall/NATIVE_FINANCIAL_USAGE.md).

## 9. Recovery/dispatch concurrency and uncertainty

Controlled Event-based tests pause execution before the writer transaction or after
its authorization commit but before the real simulator invocation. If recovery
wins, operation becomes CANCELLED and execute returns that restrictive state with
zero effects. If dispatch authorization wins, recovery makes no release and the
one authorized attempt completes. This corrects an initial test expectation of
an exception: returning CANCELLED is the existing concurrent-state response and
also correctly prevents invocation.

An actual simulator unknown outcome retains both INR 10,000 minor units of budget
and invoice exposure. Recovery cannot release it. Valid local reconciliation
settles it once; duplicate recovery/reconciliation and application restart never
invoke again or double accounting. Definitive failure returns invoice/budget
eligibility; a separate subsequent operation can settle it once. Host/database
administrators remain trusted; distributed/crash fault coverage is not a production
guarantee.

## 10. Actual demonstration results

Command:

```bash
.venv/bin/python scripts/demo_native_banking.py --output /tmp/razor-invoices-new-run
```

Final persisted [results](phase09a1/demo_final/results.json) use generated keys,
development identities, synthetic records and isolated SQLite per scenario. They
contain real gateway/simulator records, not handcrafted success responses:

| Scenario | Invocations | Unique successful effects | Final result |
|---|---:|---:|---|
| Invoice success, duplicate ID attempt, restart/replay | 1 | 1 | SETTLED once; duplicate rejected |
| Changed destination after approval/reservation | 0 | 0 | Old operation rejected; exposure retained |
| Changed invoice after approval/reservation | 0 | 0 | Old operation rejected; exposure retained |
| Concurrent full invoice allocations | 0 | 0 | One reservation; second restricted |
| Safe stale-evidence recovery | 0 | 0 | OPEN; budget/invoice released once |
| Recovery wins controlled ordering | 0 | 0 | CANCELLED; OPEN obligation |
| Dispatch wins controlled ordering | 1 | 1 | SETTLED; no recovery release |
| Uncertain then valid reconciliation | 1 | 1 | Exposure retained, then SETTLED once |
| Definitive simulator failure | 1 | 0 | FAILED; OPEN obligation |
| Evidence-bound v2 purchase and quantity recovery | 1 | 1 | One committed item; cancelled item released |

Totals for this final run: **5 simulator invocations, 4 unique successful effects**;
native invoice scenarios account for 4 invocations/3 successful effects, and the
purchase control adds 1/1. Counts come from persisted simulator invocation/outcome
rows. Correlation IDs also exist for failed/uncertain attempts and are not by
themselves evidence of settlement. All ten scenarios report zero ledger consistency
errors. Nine native snapshots validate against the new JSON Schema.

Native amount is INR 10,000 minor units (INR 100). Competing allocation totals stay
at 10,000. Safe recovery restores the 20,000-minor-unit budget exactly once. The
purchase control commits one 1,000-minor-unit item, releases a second reservation,
and leaves quantity ceiling 5 with committed 1, reserved 0, available 4. Earlier
exploratory demo directories remain preserved; demo_final is the reported run.
No external requests or new neural inference occurred in the demonstration.

## 11. Layer 4 and four-layer intelligence

Layer 1 owns new typed banking scope, evidence freshness and financial controls.
Layer 2 native inspection reuses the trusted journal with a separate versioned
advisory observation schema, same tenant/principal/agent and immutable proposal
timestamp/sequence cutoff. It reports prior native proposal/count/amount and denied
activity; future/current-operation events are excluded. Product/merchant/quantity
features are explicitly not applicable. Purchase feature extraction rejects native
inputs and excludes native histories from incompatible purchase reconstruction.
Historical Layer 2 and trusted 34-feature purchase vectors are not repurposed.

Layer 3 uses exact signed-purpose and typed financial/provenance comparisons for
this workflow. Contextual neural analysis is not necessary and not loaded. These
observations do not create approval or override restrictions. Phase 8A's purchase
DecisionContext/controller is not claimed to accept v3 native contexts; native
inspection provides its own narrow versioned advisory evidence pending a deliberate
future adapter.

Layer 4's existing export integration now receives native operation facts, approved
destination revision, invoice reference, source/snapshot/contract and lifecycle
bindings, dispatch checks, actual simulator correlation/outcome, obligation status
and recovery events. Rejected new requests are separately available through
`banking.incident`, labeled agent claims with a server-observed rejection rather
than fabricated approved snapshots. Existing evidence routing, A6 packets and
dispute/mandate simulations remain unchanged. No LLM, real receipt or external
dispute submission was added.

## 12. Original compatibility and provider readiness

Original purchase v1/v2 authorization, monetary and quantity accounting, console,
A6 four-layer evaluation, diagnostic routes, original evidence assembly/export,
logging/audit, simulated mandate/contest/accept actions and MCP restrictions remain.
Preparation's formerly split financial writes are now atomic; explicit safe
maintenance is additive. No frontend redesign occurred.

Targeted wrapper audit and [Phase 9A.2 requirements](PAYMENT_PROVIDER_INTEGRATION_REQUIREMENTS.md)
record existing read/mutation wrappers, environment base URLs/credentials,
process-local idempotency/retry/circuit behavior, raw-body webhook HMAC and missing
provider lifecycle/capability mapping. Main mandate/dispute write routes remain
403 and Layer 4 auto-response is non-dispatching. Native banking imports no external
provider. Standard test credentials do not establish specialized banking/TPAP/
mandate/payout/dispute access. No external request or provider documentation check
was performed; applicable official documentation must be checked in a separately
authorized future integration phase. Phase 9A.2 has not begun.

## 13. Validation

Initial compatibility command covering authorization, ledger, original execution
and Phase 8A.1 evidence tests: **124 passed in 35.70s**.
Final focused command:

```bash
.venv/bin/pytest -q tests/test_native_banking.py tests/test_evidence_binding.py tests/test_structured_intent_v2.py tests/test_trusted_behaviour.py tests/test_behaviour_analysis.py
```

→ **90 passed in 57.73s**, no failures/skips. Then the discovered expiry-crossing
regression ran separately: **1 passed in 0.89s**. These are separate runs, not a
claim of 91 unique tests beyond the named scope. Focused coverage includes native
signatures/downgrade, unsupported types, source revisions/isolation, duplicate invoice
identity/payment, allocation concurrency/rollback, stale evidence, replay/restart,
uncertainty/failure, both recovery orderings, legacy orphan recovery, v2 quantity
release, history cutoff/model isolation, source privileges and Layer 4 evidence.

Full safe command `.venv/bin/pytest -q` → **462 passed, 0 failed, 0 skipped,
2 existing joblib/NumPy dependency warnings in 165.03s**. Full output is saved in
[full_tests.txt](phase09a1/full_tests.txt).

`git diff --check` passes. No test was weakened. Full-suite output and focused logs
are retained under phase09a1.

## 14. Protected artifacts and historical limitation

Before changes, verified **244/244** prior current-baseline entries, **192/192**
Phase 8A session entries, **35/35** surviving historical entries and **6/6** pinned
model hashes. Those sets overlap and are not added together. A separately named,
explicitly deduplicated [287-path session baseline](phase09a1/protected_before.sha256)
additionally protects Phase 8A.1 reports, schemas, results, databases and logs;
all 287 match after implementation. It is current preservation evidence, not
historical proof. The original 68-entry manifest remains unrecovered; no repeated
exhaustive search or fabricated checksum was introduced.

No historical dataset, frozen split, model, threshold, benchmark, provisional
annotation, semantic/behavioural result or prior report was changed. Dependency
files and installed packages were unchanged. The existing ONNX model was neither
changed nor downloaded; only preexisting regression tests may load it.

## 15. Files, limitations, review and final Git state

Added banking authority/action models, native operation/source/snapshot models and
workflow helpers, recovery module, three new JSON Schemas, native demo/tests,
lifecycle/developer guide, ADR 009, provider requirements and this report/results.
Narrow edits to authorization contracts/registry, ledger reserve transaction reuse,
gateway/parser, evidence dispatch/export and behavioural journal/extractor integrate
them. Existing v1/v2 snapshot schemas and signature meanings remain unchanged.
No new dependency, external executor or AI model was added.

Remaining prerequisites: independent review of source/issuer provisioning and strong
principal authentication; external supplier/account/invoice authenticity; production
tenant isolation and immutable retention; independent crash/multi-process race and
recovery fault injection; source/contract/key revocation timing; canonicalization
and approval presentation; reviewed provider idempotency/finality and lifecycle
mapping; any partial-payment semantics. The local provider capability and SQLite
trigger model do not defend against compromised host/process/database administrators.
The native advisory adapter is intentionally narrower than the purchase controller.

Initial/final short Git status counts are **52/54** (the two additional top-level
paths are the native demo script and focused test module; package/docs changes
are inside already-untracked directories). Snapshots are in phase09a1; branch/HEAD remain main /
13eacdfd7c281d127f879432676c064ca8318372. All pre-existing dirty changes were preserved.
No reset, stash, discard, commit or push occurred. Phase 9A.1 only is implemented;
production readiness, real banking connectivity, regulatory certification and
research validation are not claimed.
