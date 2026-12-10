# Structured Intent Contract v2 — implementation requirements (Phase 5D output)

This is a requirements brief for a **later engineering phase**, not an implemented contract or a standards-compliance claim. The current signed `IntentContract` is `razor-intent-v1` with INR integer minor-unit amount and category/merchant/beneficiary limits; its `objective`, `exclusions` and `acceptable_substitutions` are signed free text (`authorization/contracts.py:54–113`). `ProposedAction` has categories and amount but no SKU or quantity (`contracts.py:142–161`). The local firewall resolves SKU, quantity, category and price from its own catalog and binds line items and quote revision to a canonical operation (`execution_firewall/local.py:143–164`, `execution_firewall/models.py`). The ledger atomically preserves monetary exposure across revisions (`financial_ledger/ledger.py:123–204`). Phase 5C showed that a rice-only objective and milk exclusion cannot currently be enforced as structured item policy.

## Required signed scope

- A new, explicitly versioned schema/envelope. Unknown fields, algorithms, currencies, wildcard grants, ambiguous product identifiers and unsupported actions fail closed. Preserve v1 verification as a **separate diagnostic/migration path**; never silently reinterpret a v1 free-text exclusion as a v2 hard field.
- Hard `allowed_product_ids` and `prohibited_product_ids` scoped to a trusted merchant/catalog namespace and catalog version. Define empty/absent semantics explicitly; prohibition takes precedence. Product aliases and category membership require authoritative resolution, not caller assertions.
- Retain category, merchant, beneficiary, action, amount, currency and lifecycle constraints. Category allowlists do not imply every product in that category serves the user's objective.
- Optional signed per-product quantity ceiling, cumulative quantity ceiling across the stable contract family, and per-item unit-price/line-total ceilings in integer minor units. Reject negative, zero where inappropriate, fractional, boolean and overflowing values. Specify treatment of bundles, variants, tax/fee changes and partially fulfilled lines before supporting them.
- Explicit approved substitution rules as structured source/target product IDs or product groups, including merchant/catalog scope and maximum price/quantity deviation. Absence means no implicit substitution authority. Free-text acceptable substitutions and soft preferences remain advisory and cannot weaken a hard exclusion.
- Preserve signed objective, free-text exclusions, preferences and confirmation triggers as context, but mark unresolved semantic restrictions for clarification or review. Do not make a model the sole authorizer of a hard financial action.

## Enforcement and binding

1. Issuance must bind an independently authenticated principal approval to the exact v2 contract digest and revision. A trusted issuer signature alone does not prove user consent.
2. Resolve merchant, beneficiary, product ID, category, quantity, unit price, fees/tax, total and quote revision from trusted server-side facts. Catalog authority is local to the present simulator; external merchant identity and catalog authenticity require separate integration evidence.
3. Construct one canonical transaction digest containing all relevant line items, quote/source revisions, identities, contract digest/revision, amount, currency and operation ID. Exact transaction approval, reservation and execution permit must bind to it. Any security-relevant change requires a new evaluation and approval.
4. Check product allow/prohibit rules, per-item and per-operation limits deterministically before reservation and recheck at the pre-dispatch linearization point. Unknown product identity or missing authoritative quantity/price is restrictive.
5. Cumulative **monetary and quantity** limits require one authoritative atomic account per contract family and tenant/principal. Revision changes retain historical committed, reserved and uncertain obligations. Monetary and quantity allocation must commit or roll back together; concurrent operations cannot overallocate either dimension. Do not infer availability from caller-supplied spend totals.
6. Revocation, expiry, supersession and key lifecycle continue to dominate a valid signature. An old revision cannot create new allocations. Refunds do not replenish monetary or quantity authority by default without an explicit signed policy and verified reconciliation.
7. Evidence must distinguish cryptographic authenticity, hard item/financial scope, semantic uncertainty, approval state, reservation, local simulated provider outcome and external execution permission.

## Deterministic versus semantic cases

| Case | Required treatment |
| --- | --- |
| Explicitly prohibited SKU, beneficiary, category, amount or quantity | Deterministic denial from signed scope and trusted facts. |
| Approved exact substitution with bounded price/quantity | Deterministic check if product mapping and quote are authoritative. |
| “Buy rice only” stated only in free text under a v1 contract | Do not claim machine-enforced item exclusion; require clarification/re-issuance or conservative review before execution. |
| “Buy groceries” with a plausible unusual item | Do not automatically call it fraud; semantic context or user confirmation may be needed. |
| “Buy ingredients for a meal” or ambiguous dairy alternative | Future semantic reasoning may suggest compatibility, but uncertainty requires clarification; no model may override hard signed constraints. |

## Migration and acceptance prerequisites

Define catalog namespaces and stable product identities; review signed schema/canonicalization and consent flow; specify quantity ledger schema/migration and crash recovery; establish exact revision continuity; add paired benchmark cases with authoritative catalog changes, item exclusions, substitutions and cumulative quantities. Require focused race, replay, approval-binding and quote-change tests plus independent security review before any external provider use. Preserve the existing v1 diagnostic and v2 financial execution restrictions throughout migration. RazorBench Phase 5D metrics are development evidence only; independent human labels and a larger frozen evaluation set remain future work.
