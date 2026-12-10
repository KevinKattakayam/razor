# Phase 9A.2 provider integration prerequisites

Design inventory based only on repository code; no external requests or official
provider capability validation were performed in Phase 9A.1. Nothing here enables
external execution or promises access to a particular product/API.

## Existing implementation inventory

`integrations/razorpay/client.py` contains read wrappers for mandate fetch, dispute
list and dispute fetch; mutation wrappers for mandate create/update/revoke/pause/
resume/approve/reject, dispute accept/contest and document upload. These are code
surfaces, not proof of provisioned functionality or endpoint correctness. No
supplier-invoice banking executor, payout beneficiary provisioning, verified
settlement query or native-operation adapter exists in these wrappers.

Configuration uses environment credentials, standard API base URL and a configurable
TPAP base URL. The client does not certify credentials are test-only or enforce a
credential-prefix boundary. Specialized TPAP/bank/mandate/dispute provisioning and
provider-specific fields remain prerequisites; standard test credentials must not
be assumed to grant access. Existing documentation is not an integration contract.

The client adds a request ID and mutation idempotency header, with an in-memory
response cache and lock. That cache is process-local, not crash-safe deduplication
or proof that every provider endpoint honors the header. Retries use exponential
backoff for selected transient HTTP statuses and network exceptions; circuit
state is process-local. Retrying a possibly successful financial write requires
verified provider idempotency and reconciliation, not just this wrapper.

`integrations/razorpay/webhooks.py` verifies raw-body HMAC-SHA256 with a configured
secret and constant-time comparison. Authentication of a webhook alone does not
establish event freshness, uniqueness, ordering, financial identity, endpoint
semantics or final settlement. A persistent replay inbox and independently
validated lifecycle mapping remain required.

`main.py` mandate/dispute mutation routes return 403. Layer 4 auto-response records
recommendations and performs no provider writes. Native payments use only the
existing capability-controlled SQLite simulator; no external client is imported
by the banking workflow. The existing wrappers remain unchanged.

## Required integration decisions before any implementation

1. Verify the applicable product, access agreement, test environment and exact
   endpoints/fields against current official provider documentation and provisioned
   permissions. Keep read-only investigation separate from write enablement.
2. Define authenticated beneficiary/supplier/invoice ingestion, external account
   ownership verification, currency and supported payment semantics. Local fixture
   grants are not bank verification.
3. Map the native canonical operation, signed destination revision, invoice identity,
   approval and immutable snapshot to an authenticated provider request. Persist
   request digest, evidence digest, permit, provider idempotency key and destination
   fingerprint; block any payload substitution at dispatch.
4. Define provider states, definitive versus provisional acknowledgements, rejection,
   partial/final settlement, cancellation cutoff and reconciliation truth sources.
   Local OPEN/RESERVED/OUTCOME_UNCERTAIN/SETTLED labels cannot be assumed to map
   directly onto arbitrary provider statuses. Partial invoice payments remain
   unsupported until independently specified and tested.
5. Use durable outbox/inbox and verified provider idempotency. Keep network I/O
   outside database transactions. A crash after local authorization or possible
   provider dispatch retains exposure; recovery must never infer failure from age.
6. Validate authenticated outcome identity, amount, currency, operation/destination
   binding, event replay, out-of-order events and duplicate reconciliations. Never
   reuse simulator authority or a local fixture override as provider evidence.
7. Add independent security review of provisioning, strong principal authentication,
   dispatch races, key/contract revocation, source freshness, canonicalization,
   safe recovery, crash fault injection and tenant isolation. Require a bounded,
   human-approved test plan with explicit write authorization before activation.
8. Preserve advisory-only neural/behavioural interpretation. Formal compliance,
   production readiness and real prevention claims require separate validation.

Phase 9A.2 has not been started. External writes remain disabled.
