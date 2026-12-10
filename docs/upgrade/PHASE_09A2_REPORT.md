# Phase 9A.2 — Offline provider integration and durable payment evidence

## 1. Executive summary

Implemented a provider boundary, an offline-validated RazorpayX payout adapter,
immutable request/idempotency journal, bounded attempt handling, authenticated
durable webhook inbox, transactional reconciliation and redacted Layer 4 exports.
Native invoices continue through the existing signed-authority, evidence, approval,
reservation and single-use permit gates. The operational default remains the local
simulator; the optional provider emulator is server-selected for native invoices.
Purchases continue through the original simulator.

No real/test provider authentication or financial API call was performed. Official
public documentation was retrieved through the web research tool. Offline results
are not Razorpay responses, bank confirmations or external integration validation.
External transport cannot be enabled through configuration/environment variables.
Phase 9B is requirements-only and has not been implemented.

## 2. Official sources and capability matrix

[Documentation review](phase09a2/OFFICIAL_DOCUMENTATION.md) records exact normalized
URLs, access date **2026-12-10**, inaccessible guessed paths, replacements and
unresolved inconsistencies. The machine-readable
[capability matrix](../../payment_provider/capabilities_v1.json) distinguishes local
implementation, documentation, provisioning, offline validation and lack of external
verification for Payments/Orders, RazorpayX Payouts, Contacts/Fund Accounts, TPAP
mandates, Disputes and Refunds. External verification is NOT_PERFORMED throughout.

The outgoing candidate is the [bank-account payout API](https://razorpay.com/docs/api/x/payouts/create/bank-account),
not a customer collection/order endpoint. The new mapping uses the payout-specific
[idempotent request contract](https://razorpay.com/docs/api/x/payout-idempotency/make-request).
Separate product provisioning remains required; existing credentials were not
inspected or used to infer access.

The [specific payout lifecycle](https://razorpay.com/docs/x/payouts/states-life-cycle)
describes reversals after processed and account-specific failed/reversed behavior,
while the [general webhook guide](https://razorpay.com/docs/webhooks/validate-test)
advises ignoring later events after terminal statuses. This implementation preserves
reversal evidence and requires review instead of assuming irreversibility or
restoring budget. Mode lists also differ between payout reference pages; the offline
adapter deliberately limits itself to IMPS/NEFT. Full TPAP device/header and legacy
wrapper compatibility remains unverified despite locating official mandate pages.

## 3. Adapter architecture and environment isolation

`payment_provider.adapter` defines a provider-independent adapter/runtime protocol
for capabilities, typed operation validation, exact request construction/validation,
outcome normalization, dispatch preparation, status, event interpretation,
reconciliation and evidence export. One concrete RazorpayX-compatible mapping is
implemented. `OfflineTransport` is a persistent SQLite emulator with no network
client; only a fixed relative payout endpoint exists.

Operating modes are explicit: LOCAL_SIMULATOR and OFFLINE_PROVIDER_FIXTURES are
supported locally; EXTERNAL_TEST_READ_ONLY, EXTERNAL_TEST_WRITE_DISABLED and
EXTERNAL_LIVE_DISABLED remain unavailable. `AdapterConfig` accepts only synthetic
offline account/fund identifiers, fixed zero-valued dummy source account and the
offline environment, with no credential/URL fields. Server configuration is pinned
by digest; restart without it or with a conflicting mapping fails closed rather
than falling back to another provider.

The centralized `policy.require_offline` rejects non-emulator transports before
new provider dispatch and legacy Razorpay client request invocation. Even legacy
read wrappers are external-disabled in this phase. Existing mandate/dispute routes
still return 403. No MCP provider selection/tool or CLI external mode was added.
Retry/recovery/webhook workflows cannot initiate external transport or issue new
financial authority. The pytest guard rejects non-loopback Internet socket
connections, preserving in-process/local test infrastructure. This is an application
boundary, not protection against arbitrary malicious host Python/OS code.

## 4. Canonical payout mapping and charges

The strict configuration schema is [config_schema_v1.json](../../payment_provider/config_schema_v1.json).
The adapter resolves an operator-provisioned mapping for the exact approved
beneficiary, synthetic destination and source revision. Agent requests cannot create
contacts/fund accounts or supply a different destination/provider/environment.

The request includes the synthetic source account, mapped fund-account ID, exact
integer INR principal amount, selected supported bank mode, `vendor bill` purpose
classification, a bounded digest reference and notes hashing approved operation,
snapshot, obligation/invoice and purpose. A substituted amount/currency/destination/
purpose/mode/reference/notes fails exact request binding. Responses/events must
match the persisted financial fields and observable purpose/mode/notes.

The documented payout amount excludes fees/tax. Fixtures support explicit zero
fees/tax only; missing/nonzero charges remain unresolved. Real unknown charges
cannot expand budget or make an external operation eligible. No external fee or
account-ownership verification is claimed.

## 5. Persistent idempotency and dispatch journal

The existing gateway inserts the immutable provider request, SHA-256 digest,
UUID-v4 payout key, operation/contract/snapshot/approval/reservation/permit references,
provider/account/environment and configuration digest **inside the same transaction**
that consumes approval/permit and moves operation/reservation to DISPATCH_PENDING.
The key uses `X-Payout-Idempotency`; no generic endpoint-wide support is assumed.
The ledger/invoice allocation and all deterministic controls remain authoritative.

Each transport attempt is persisted as STARTED_POSSIBLE_RECEIPT before I/O, then
records outcome if available. Request/key remain immutable across retries/restarts.
The simulator default has not been replaced by an alternate banking executor.
Application operation idempotency, provider request key, webhook event identity and
business invoice uniqueness remain distinct controls.

Crash handling:

| Boundary | Result |
|---|---|
| Before authorization commit | No durable provider dispatch; existing proven-undispatched recovery can apply. |
| After authorization, before invocation | Permit/journal/exposure persist; no blind resend on restart. |
| After STARTED, before known receipt | Possible receipt retained; original key/request preserved. |
| After provider emulator acceptance, response lost | Exposure remains uncertain; no fresh key/fallback. |
| Response observed, persistence incomplete | STARTED remains; reconciliation required. |
| During inbox financial application | Savepoint/transaction rolls back accounting; pending/failed processing can be retried. |

No write lock spans transport I/O. Local transactions do not establish external
exactly-once payment effects. Explicit authenticated offline continuation reuses the
same bound request/key and has a persistent three-attempt ceiling. Auth/unknown HTTP
errors stop retry for review; timeout/rate-limit retry is manual/bounded, with no
automatic backoff or provider fallback. Future external retry expiry, retention,
backoff and idempotency guarantees require independent review.

## 6. Lifecycle and reconciliation

HTTP success records an observation, not settlement. Pending, queued, scheduled and
processing retain uncertain exposure. An account-correlated signed processed event
or explicit offline status lookup applies existing simulated success exactly once.
The ledger's reconciliation implementation now has a transaction-aware entry point,
shared by the original wrapper and inbox, so event application and financial updates
commit together. Native invoice status remains derived from that same ledger.

Duplicate processed events cannot increment committed amounts again. Older
intermediate observations do not regress processed/processing state. Failed,
cancelled and rejected observations retain exposure pending authoritative,
account-specific reconciliation. Contradictory terminal states are quarantined and
latch review; a delayed intermediate event does not erase failure evidence.

A reversal appends a compensating observation with amount/reference and review
requirement. It does **not** decrement committed money, restore spending authority,
reopen the invoice, erase settlement or authorize repayment. Uncertain reversals
also retain exposure. Independent reconciliation and renewed authorization are
future prerequisites; no refund or bank credit is fabricated.

Explicit offline status lookup requires the persisted provider ID. No provider
lookup-by-idempotency capability is invented. Lookup and webhook evidence are
separate, and neither clears reversal/conflict review automatically.

## 7. Webhook security and durable inbox

The receiver authenticates original raw bytes with HMAC-SHA256 and constant-time
comparison, bounded to 64 KiB. Current/previous synthetic secrets support controlled
rotation. Missing/malformed signatures, missing/invalid event IDs, duplicate JSON
keys, non-finite values and malformed envelopes reject. Signature authentication is
separate from console/agent credentials. Body-supplied tenant identifiers never
select financial scope.

Configured provider account/environment, immutable request reference, provider ID
and matching amount/currency/fund-account/purpose/mode/notes correlate the event.
Unknown/foreign/inconsistent associations quarantine. The event-ID header is a
deduplication identity, not separately signed financial authority. Identical
concurrent deliveries yield one pending event plus a duplicate count. Reused event
IDs with different payload digests create durable conflict evidence; pending
originals are quarantined and correlated operations require review.

Accepted receipt is durable before acknowledgment. Pending→applied processing and
ledger updates share a writer transaction/savepoint. Exceptions roll back financial
changes and retain FAILED_PROCESSING or, on process death before commit, PENDING.
Bounded explicit `process`/`retry_failed` maintenance requires no worker platform.
Concurrent processors cannot apply the same event twice. Quarantine and original
payload digests remain available for investigation.

The existing `/v1/webhooks/razorpay` route now requires an explicitly host-configured
offline gateway/inbox and returns 503 if absent, replacing stateless acceptance.
It streams/bounds raw bytes, persists receipt and performs no dispatch. Collection,
dispute and mandate payloads are not treated as payout events. This intentional
compatibility change is documented; generic event products need separate future
handlers. New route tests use direct ASGI transport after a TestClient lifespan
context stalled; the legacy HTTP regression also passed unchanged. No production
webhook deployment is claimed.

## 8. Financial sources and Layer 4

Provider observations establish only scoped status observations of the mapped payout.
They do not establish invoice validity, unrelated beneficiary ownership, source
account truth or production entitlement. Account configuration and destination↔fund
mapping remain trusted local host provisioning, separately version-bound to approved
financial facts. Observation time and server receipt/application are distinct.

Authenticated existing Layer 4 export now includes original signed approval/snapshot,
provider/environment, operation/request digests, stable key, dispatch/attempt history,
verified webhook digest/secret-ID references, lifecycle/reconciliation observations,
review/uncertainty and compensating records. Provider exports omit credentials, full
requests, source-account numbers and raw financial payloads. Synthetic source facts
remain explicitly local. Native duplicate-invoice incidents remain traceable.
Existing A6/dispute evidence routing and console were not redesigned.

## 9. Actual offline demonstration

Command:

```bash
.venv/bin/python scripts/demo_provider_integration.py --output /tmp/razor-provider-new-run
```

[Persisted results](phase09a2/offline_demo_v1/results.json) and manifest contain actual
SQLite emulator, inbox, budget/invoice and local simulator records. The sequence
covers A–P: approved mapping, rejected tampering, stable retry, conflicting key,
possible-acceptance timeout, valid/tampered webhooks, concurrent duplicates,
out-of-order delivery, unknown/foreign mappings, reversal, restart, safe undispatched
recovery, duplicate invoice, external transport rejection and original purchase.

Observed counts:

| Measure | Actual |
|---|---:|
| Offline emulator transport calls | **5** |
| Of those, payout POST calls | **4** |
| Of those, offline status lookup calls | **1** |
| Unique offline provider payouts | **1** |
| Unique offline provider financial effects | **1** |
| Separate original purchase simulator invocations/effects | **1 / 1** |
| External application/provider API requests | **0** |
| New demo neural inference requests | **0** |
| Ledger consistency errors | **0** |

The rejected conflicting-key transport call is included in the count; a rejected
external attempt made zero transport calls. Manual timeout continuation retained
INR 10,000 minor units (INR 100) in uncertain budget/invoice exposure. Concurrent
processed delivery/application committed that amount once. The subsequent reversal
left it committed/SETTLED with review required and an auditable adjustment; it did
not create a credit or new payment. Different-operation duplicate invoice attempts
produced no additional effect. Restart preserved the key and did not dispatch.

A separate stale, undispatched operation released 10,000 minor units once; repeated
recovery returned no second release and its transport call count stayed zero. The
purchase control committed one item and safely released another reservation,
retaining quantity consistency. Offline emulated responses/effects are not real
Razorpay outcomes. Official documentation web retrieval did occur; the application
counts above do not purport to count research-tool HTTP fetches.

## 10. Validation

Focused command:

```bash
.venv/bin/pytest -q tests/test_payment_provider.py tests/test_native_banking.py tests/test_evidence_binding.py tests/test_platform_hardening.py
```

**98 passed in 94.83s**, zero failures/skips. Coverage includes capability/config
isolation, exact request binding, immutable/persistent idempotency, crash/timeout,
raw signatures/rotation, durable receipt, conflicting identity, concurrent event
processing, out-of-order/terminal conflict, fee/amount/currency/destination mismatch,
reversal, processing rollback/retry, duplicate invoice, original quantity recovery,
Layer 4 redaction and original native/evidence/platform restrictions. A separate
legacy local API regression passed unchanged. Interrupted focused runs were stopped
while isolating the new lifespan test harness; no full-suite test was weakened.

Full safe command `.venv/bin/pytest -q` → **497 passed, 0 failed, 0 skipped,
2 existing joblib/NumPy dependency warnings in 187.09s**. Output is saved in
[full_tests.txt](phase09a2/full_tests.txt). `git diff --check` passes.

## 11. Artifact integrity and repository state

Initial branch/HEAD: main / 13eacdfd7c281d127f879432676c064ca8318372, already dirty.
Initial/final short status counts are **54/59**, with snapshots in phase09a2.
The extra entries are the provider package, demo/test modules, test guard and newly
modified tracked Razorpay client. Existing user changes were preserved;
no reset, stash, discard, checkout, commit, push or model/dependency installation.

All **287/287** recorded paths matched at the start. A new explicitly deduplicated
**330-file** preservation set additionally covers Phase 9A.1 outputs and excludes
the one requirements document explicitly requested to change. All 330 match after
implementation. The prior 287 set consequently has **286 unchanged files plus one
authorized document update**: DISPUTE_INTELLIGENCE_REQUIREMENTS.md. Its original
bytes were preserved and match its original recorded hash; the before/after hashes
are saved in authorized_document_change.json. No financial/model/dataset/result
artifact changed. Overlapping checksum sets are not added together.

The original 68-entry manifest remains unavailable; no fabricated historical
checksums or repeated exhaustive search were introduced. All **six pinned model file hashes match** their provision manifest; no new model or historical threshold was changed.

## 12. Files, limitations and next-phase readiness

Added `payment_provider/{policy,adapter,transport,runtime}`, config schema, capability
matrix, synthetic fixtures and developer guide; offline demo/test modules; safe pytest
network guard; report, source review, results and future checklist. Narrow edits to
the gateway, native inspection/evidence export, original reconciliation transaction
reuse, Razorpay transport guard and webhook route provide integration. Updated
DISPUTE_INTELLIGENCE_REQUIREMENTS.md only as requested. No dependency change.

External blockers remain product entitlement/provisioning, external field-specific
source authenticity and fund-account mapping verification, exact fee exposure,
production principal/secret controls, independent security review, durable provider
idempotency/finality/expiry and account-specific reversal semantics. Application
triggers/capabilities do not protect against compromised host/database administrators.
Unknown receipts, unsupported events and unresolved review latches intentionally
retain exposure. The offline zero-charge fixture profile is not production readiness.

[Future sandbox checklist](phase09a2/FUTURE_SANDBOX_VALIDATION.md) requires separate
read-only verification, independent review and explicit approval of a reviewable
minimal test transaction before any later write. No secret was requested or printed.

Phase 9B prerequisites now use native lifecycle/provider evidence for case creation,
timelines, human investigation, integrity/retention, reconciliation and human-approved
product-specific submission. Card disputes, payout investigations/reversals, refunds
and TPAP mandate issues remain distinct. Simulated contest/accept and mandate actions
are preserved; a universal dispute endpoint is not invented. Phase 9B is not started.
