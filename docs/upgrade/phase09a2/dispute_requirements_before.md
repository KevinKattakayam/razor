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
