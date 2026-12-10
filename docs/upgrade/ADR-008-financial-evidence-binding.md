# ADR 008 — Evidence-bound local purchases

Decision before implementation: extend the existing purchase gateway only. A bank
transfer needs a distinct canonical operation, signed scope, obligation settlement
and provider interface; a SKU must not impersonate an invoice payment.

1. Only a separately provisioned `financial_source` identity with an operator
   grant for the exact record kind may ingest local financial facts. Principal
   approval credentials and agents have no source authority.
2. Beneficiary registry establishes synthetic destination identity; purchase
   obligation registry establishes operation reference, beneficiary, purpose,
   amount and currency. Catalog and signed contracts retain their existing roles.
3. Records append revisions; snapshots and lifecycle bindings are append-only,
   with SQLite triggers against application updates/deletes. Host/database admin
   remains trusted; hashes are integrity checks, not evidence of external truth.
4. Operation digest is computed first; snapshot includes that operation and source
   revisions. Approval, reservation and consumed permit reference the same snapshot
   through immutable binding rows. There is no circular digest dependency.
5. Server-enrolled merchants require evidence on every route, including preexisting
   operations. Enrollment has no caller flag or public downgrade operation.
6. Dispatch revalidates snapshot integrity, current revisions, expiry and eligible
   obligation under the existing BEGIN IMMEDIATE transaction. Ingestion takes the
   same writer lock. Commit of permit consumption plus DISPATCH_PENDING is the
   authorization linearization point; updates after it cannot undo dispatch.
7. Simulator I/O remains outside that transaction. Existing persisted idempotency,
   recovery and reconciliation retain exposure for uncertain outcomes. Evidence
   changes never release possibly dispatched obligations.
8. This is local provisioning and development authentication, not real account
   ownership, production authentication, banking integration or external atomicity.
   AI analysis remains advisory and cannot supply a required financial fact.
