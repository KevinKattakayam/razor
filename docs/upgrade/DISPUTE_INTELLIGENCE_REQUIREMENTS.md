# Future Layer 4 financial dispute intelligence

Design requirements only; Phase 8A adds a read-only export attachment. Existing
liability routing, simulated actions and provider wrappers retain their semantics.

- Assemble incident packets from authenticated transaction, contract, approval,
  reservation, dispatch and reconciliation records. Include a point-in-time
  timeline with both event and server availability times, source revisions and
  canonical digests. Preserve original records and distinguish claims from facts.
- Join mandate signatures and lifecycle checks, trusted behavioural observations,
  semantic methods and provenance dependencies using tenant, principal, operation
  digest and contract revision. Preserve missing evidence and correlated origins.
  Verify content integrity and source authority separately; hashes alone prove
  neither identity nor truth.
- Support duplicate-invoice and unauthorized-payment investigations with verified
  invoice identity, payment status and provider reconciliation. An uncertain
  outcome must stay uncertain; no inferred refund or payment-prevention claim.
- Introduce tenant-scoped cases, human assignments, review decisions and append-only
  audit histories. Define retention, legal holds, access control and redacted
  exports before storing sensitive source documents.
- Produce provider-specific evidence only against documented, independently
  verified capabilities. Existing Razorpay wrappers do not establish that a
  provider accepts a proposed format or supports an additional dispute operation.
- Keep contest/accept and mandate pause/resume/revoke simulations explicitly local.
  Any future submission or external mandate modification requires authenticated
  human approval bound to the exact evidence snapshot and action, provider
  authorization, idempotency, recovery and independent security review.
- Track reconciliation and recovery separately from advisory routing. Preserve
  uncertain dispatch exposure, record verified acknowledgements and support
  retries without duplicate financial effects.

Current integration: `layer4_evidence.financial_advisory.attach_financial_advisory`
returns a copy of an existing EvidencePacket export. It validates context and
explicit operation/contract references, includes structured advice, and preserves
original routing. Trusted lookup of those references is a prerequisite; callers
must not join unrelated packets using a display transaction ID. This internal
Python helper is not an authenticated ingestion or dispute-submission endpoint.

## Phase 9A.2 integration prerequisites for Phase 9B

Native invoice incidents can now reference immutable operation/contract/snapshot,
scoped invoice identity, signed destination revision, approval, monetary/invoice
allocation and consumed permit. Offline provider evidence adds canonical request
digest, stable payout key, dispatch/attempt history, verified webhook payload-digest
references, account/environment scope, processing/reconciliation outcomes, review
latches and reversal observations. Preserve observation and recording times and
separate synthetic local outcomes from verified future external observations.

Create incidents from deterministic rejection, possible dispatch/timeout, conflicting
signed observations, duplicate invoice attempts, recovery events and reversal review.
Timelines must show original approvals, revisions, permit authorization commit,
transport attempts, source changes, inbox receipt/application and reconciliation.
A case must retain missing facts and contradictory evidence; an authenticated
webhook does not establish invoice validity or beneficiary ownership.

Keep distinct case types: customer/card-payment disputes, outgoing payout
investigations, payout reversals, customer refunds and UPI mandate/TPAP issues.
They have different provider identities, products, provisioning and submission
mechanisms. Do not route all incidents through the Payments dispute endpoint.
No payout dispute-submission capability is inferred from payout webhooks.

Phase 9B needs tenant-scoped cases, human assignments and adjudication, retention/
legal holds, integrity-checked redacted bundles, verified reconciliation history,
and provider/product-specific formatting checked against official documentation.
Mandate pause/resume/revoke and accept/contest remain explicit local simulations
until a separately authorized, human-approved submission phase. Submission approval
must bind exact case evidence/action; it must not imply financial execution or
clear a reversal review latch. Simulator effects and offline provider records must
never be presented as bank confirmations or real dispute receipts.

Reversal notifications alone do not restore spending authority or reopen an invoice.
Independent authoritative reconciliation, review and renewed signed financial
permission are prerequisites for any future repayment. Phase 9B is not implemented.
