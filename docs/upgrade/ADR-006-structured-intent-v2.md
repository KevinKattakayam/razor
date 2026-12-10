# ADR-006: Structured intent v2 in the local execution boundary

Status: Phase 7A design decision, 2026-12-10.

1. **Product identity.** A product is identified by the tuple `(tenant, merchant, SKU)` from the server-controlled local catalog. Display names and caller descriptions have no authority. Cross-merchant SKU equality and aliases imply no equivalence. Only integer `each` quantities are supported.
2. **Catalog authority.** Catalog provisioning remains a separate local privileged operation. The existing product and merchant revisions and quote digest bind the resolved category, beneficiary, unit price and quantity to transaction approval. This authority is only for the local simulator, not an external merchant.
3. **Atomic quantity accounting.** Cumulative quantity ceilings must share the monetary ledger's `BEGIN IMMEDIATE` transaction and reservation lifecycle. A v2 operation with a cumulative ceiling must not dispatch unless both allocations and transitions are implemented atomically. Historical v1 consumption cannot be assumed to have zero quantity.
4. **Approval and execution binding.** Principal contract approval binds the exact signed contract digest. Transaction approval, reservation, permit and provider operation bind the canonical operation digest. Any product, quantity, price, quote or contract revision change requires a new proposal and approval.
5. **Version compatibility.** V1 signed bytes and envelope remain unchanged. V2 has an explicit schema and envelope, with strict version dispatch. V1 free text never becomes a structured permission or exclusion automatically.
6. **Migration.** A v2 revision requires a new trusted signature and principal approval. Monetary obligations continue in the existing contract family. Historical quantity obligations require verified reconstruction or restrictive migration; no reset through revision or aliases. Unsupported product units, equivalence and partial fulfillment are denied.

The execution kernel must continue to deny external payment writes. A v2 verification result alone is not an execution permit.
