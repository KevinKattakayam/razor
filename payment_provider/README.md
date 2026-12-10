# Offline provider integration and durable webhook guide

The operational default remains the existing LOCAL_SIMULATOR. The optional
OFFLINE_PROVIDER_FIXTURES mode routes **native supplier invoices only** through the
existing gateway's permit boundary and a SQLite RazorpayX-compatible emulator.
Purchases retain their original simulator. All external modes are defined but
unavailable; no environment variable enables writes or reads to an external client.

```bash
.venv/bin/python scripts/demo_provider_integration.py --output /tmp/razor-provider-new-run
.venv/bin/pytest -q tests/test_payment_provider.py
```

Use a new output directory. The demo persists request/journal/inbox/ledger/emulator
state and records transport calls separately from local simulator effects. All
records are synthetic; they are not Razorpay responses or bank confirmations.

## Trusted server setup

```python
from execution_firewall import LocalFirewall
from payment_provider import AdapterConfig

config = AdapterConfig(
    tenant_id='tenant', principal_id='person', provider_account_id='acc_fixtureA',
    mappings=({'beneficiary_id':'payee', 'destination_ref':'synthetic:supplier-a',
               'destination_revision':1, 'fund_account_id':'fa_fixtureA'},))
fw = LocalFirewall('local.sqlite', provider_config=config,
    provider_webhook_secrets={'current': b'synthetic-local-secret-at-least-20-bytes'})
```

Generate/provision identities, source records and signed v3 authority using the
existing native invoice developer workflow. `scripts.demo_native_banking.fixture`
and the new demo contain complete runnable setup with generated signing keys.
Agent callers still supply operation/contract/obligation references, never URLs,
credentials, provider/environment, destination mapping or enforcement flags.
Mapping configuration is trusted host provisioning, pinned by digest in SQLite;
changing it or restarting without a persisted configuration fails closed.

Call the existing propose_invoice → approval inspection/decision → prepare →
execute methods. Prepare still allocates the original budget and invoice atomically.
During execute the adapter constructs an exact request using the approved operation
and snapshot, then the same permit transaction persists an immutable dispatch
record and UUID key. Invalid mapping/unsupported amount fails before dispatch.
External account ownership, charges and provider entitlement are not established.

The request uses a dummy source-account number, synthetic fund-account mapping,
integer amount/currency, supported bank mode, `vendor bill` classification and a
40-character digest reference. Notes bind operation/evidence/obligation/purpose
hashes without exporting raw invoice purpose. Mapping is revision-specific; no
contact/fund account is created from invoice text. The payout key is UUID v4 under
`X-Payout-Idempotency`, not the legacy wrapper's generic header. Fees are zero only
in fixtures. Missing/nonzero charges quarantine observations; unknown real fees
never enlarge authorized exposure or make external execution eligible.

## Dispatch, retries and crashes

Original immutable request, digest, key and contract/evidence/approval/reservation/
permit references are committed before any possible transport receipt. STARTED
attempts are separately persisted before I/O. A crash before/after receipt or before
response persistence keeps DISPATCH_PENDING/OUTCOME_UNKNOWN exposure. No network
call runs under the writer lock. Restart processes pending inbox items and never
blindly resends. Gateway replay returns existing status.

A separately authenticated principal may explicitly continue a possibly authorized
**offline** attempt with `fw.integration.retry(auth=principal, operation_id=...)`.
It reuses the saved exact request/key, verifies persisted operation/permit binding,
and never issues a new permit. At most three total attempts are permitted across
restarts, including STARTED attempts without a result. Auth/unknown HTTP errors stop
retries for review. Rate limits/timeouts allow only bounded explicit retries; there
is no automatic fallback, live circuit reset or fresh-key retry. This is a persistent
attempt ceiling, not production network backoff certification. External enablement
would require independently reviewed idempotency retention, expiry/retry policy,
bounded timeouts, backoff and authoritative status reconciliation.

A lookup uses `fw.integration.lookup_and_reconcile(auth=principal, operation_id=...)`.
Only the offline emulator's persisted provider ID is queried; no provider lookup by
idempotency key is invented. Missing correlation stays unresolved. Lookup observations
are distinct from webhooks and cannot clear reversal/conflict review. Application
request identity, provider key, event ID and invoice uniqueness are four separate
controls. None proves external exactly-once settlement.

## Webhook ingestion and inbox

```python
ack = fw.integration.receive(raw=original_bytes,
    signature=signature_header, event_id=event_id_header)
results = fw.integration.process(limit=100)
results = fw.integration.retry_failed(limit=100)  # explicit bounded maintenance
fw.recover_local()  # no payout retry; processes existing pending observations
```

Signature is HMAC-SHA256 over raw bytes; receive bounds the body to 64 KiB, validates
hex signature in constant time, permits current/previous secrets, then validates
JSON (including duplicate keys/non-finite rejection). The event-ID header is required.
It is a deduplication identity, not independently signed financial authority.
Configured account/environment identify the trust scope; tenant fields in a body
never select a tenant. The immutable request reference plus payout ID and exact
amount/currency/fund-account/purpose/mode/notes correlate the operation. Unknown,
foreign, missing or inconsistent evidence is quarantined.

Accepted events are stored before acknowledgment. Identical deliveries increment a
duplicate count. Reused IDs with different payload digests are durably quarantined;
pending originals are not applied, and matching operations require review. Event
application and ledger reconciliation share one writer transaction/savepoint. An
interrupted application rolls back accounting and remains FAILED_PROCESSING or,
on process death before commit, PENDING. Maintenance retries failed processing with
no new payment request. Event records, observations and adjustments persist.

The existing `/v1/webhooks/razorpay` endpoint now requires a host-provisioned
`app.state.offline_payment_gateway = fw`; without a durable inbox it returns 503.
It streams/bounds raw bytes, uses signature/event headers independently of Basic
console authentication, and only acknowledges persisted receipt. No environment
file automatically provisions this runtime. It does not auto-process/dispatch.
Collection/dispute/mandate events are not payout events and need separate future
product-scoped handling. This replaces the prior stateless acceptance-only route.

## Financial lifecycle policy

| Observation | Local financial action |
|---|---|
| HTTP success, pending/queued/scheduled/processing | Record observation; retain uncertain exposure. |
| Signed correlated processed / explicit offline status lookup | Apply the existing ledger's simulated success exactly once in the inbox transaction. |
| Duplicate processed / older intermediate state | Preserve settlement; record without financial regression. |
| Failed/cancelled/rejected | Retain exposure until account-specific authoritative reconciliation; no automatic budget release. |
| Reversed | Append compensating observation and review requirement; preserve committed/uncertain exposure and invoice allocation. |
| Contradictory terminal states or conflicting event identities | Quarantine/review; no automatic new authority. |

Processed is not treated as irreversible. A reversal signal does not prove a bank
credit or authorize repayment. Even when observed after an offline success, it
never deletes the prior settlement, restores budget or reopens the invoice. Current
review latches require future independent resolution; they cannot be cleared by a
favourable model, repeated webhook or ordinary confirmation.

## Evidence and boundaries

Authenticated `fw.evidence.export` and existing Layer 4 attach_financial_binding
include redacted provider journal references, key, request digest, attempt history,
verified inbox digest/secret-ID references, status observations, compensating events,
review status and original financial bindings. Raw credentials, source-account
numbers and full provider request bodies are not included in provider exports.
Existing synthetic snapshot facts remain clearly local. `banking.incident` includes
business-level duplicate-payment denials. No disputes or external mandates are sent.

`policy.require_offline` rejects non-emulator transport objects before legacy client
requests or new dispatch. The emulator accepts fixed relative payout endpoints and
has no socket client. Pytest blocks non-loopback Internet socket connections. This
is an application/transport boundary, not an OS firewall against compromised host
code. Direct arbitrary Python, SQLite administrators and secret provisioning remain
trusted, as in prior phases.
