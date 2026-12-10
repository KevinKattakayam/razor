# ADR 009 — Native supplier invoice payments and safe reservation recovery

Native supplier invoice operations require a separate v3 signed authority family;
purchase v1/v2 schemas and signatures remain unchanged. An invoice operation has
supplier, obligation, invoice and synthetic destination facts, without carts/SKUs.
Other proposed banking operation types remain rejected until their semantics exist.

Reuse the existing SQLite execution kernel, approvals, snapshot/binding tables,
monetary reservations, consumed permits and capability-controlled simulator. Native
source kinds have separate field grants. Invoice identity is unique within tenant,
principal and supplier scope, with immutable stable reference mapping. Full payment
only; an outstanding allocation or any settled full payment prevents another.

Invoice allocation rows reference original financial reservations; financial states
are derived by joining those rows. Prepare now calls the same ledger reservation
logic under the gateway's writer transaction and commits budget, invoice/quantity
allocation, evidence binding and PREPARED together. Failure rolls back all writes.
No duplicate mutable balance cache or parallel financial executor is introduced.

Dispatch authorization still linearizes at the commit that consumes approval and
permit and persists DISPATCH_PENDING. Source updates and recovery contend on this
writer lock. Simulator I/O follows commit, using the exact canonical native payload
and snapshot digest. A local transaction is not an external provider transaction.

Recovery is authenticated, principal-scoped, bounded and explicitly invoked. Only
PROPOSED/PREPARED operations with no permit/provider evidence and a matching RESERVED
reservation can be released for ineligibility or principal cancellation. Historical
reserve-before-final-prepare orphans can be found by operation ID. Possible dispatch
and uncertainty always require reconciliation. Derived invoice/quantity allocations
are released atomically with their original monetary reservation.

Native intelligence reuses the point-in-time journal with a separate advisory
observation schema; product-specific features are not applicable. Purchase models
and Phase 8A's purchase context are not silently fed incompatible native vectors.
Provider writes, production authentication, external-source verification, partial
invoice payments and Phase 9A.2 integration remain out of scope.
