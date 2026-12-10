# Phase 10A/10B API integration specification

Requirements only; no frontend redesign or dashboard phase is implemented here.

| View | Actual source | Scope and unavailable states |
|---|---|---|
| Operation list | GET `/v1/local/overview/operations`, ID cursor | Principal/investigator principal-scope; agent owned operations. Integer INR amounts, original reservation state; never aggregate attempted amount as loss. |
| Approval queue/detail | `/principal/pending-approvals`, `/approvals/{id}` | Principal only; display expiry; reinspection and exact operation/snapshot echoes before decision. |
| Agent operation | `/operations/{id}` | Bound agent; native obligation or purchase quantity account from original ledger. Investigator cannot impersonate agent. |
| Saved financial intelligence | `/operations/{id}/assessment` | Agent; explicit native descriptive/saved purchase risk/unavailable states. No score normalization, approval or model-load claim. |
| Financial evidence | `/operations/{id}/evidence`, case timeline | Agent/principal original bindings; investigator via case. Current source projection distinguished from cutoff evidence. |
| Exposure and reconciliation | Case detail/exposure/timeline; operation reservation state | Exact per-currency buckets; uncertainty/reversal nonadditive annotations. No duplicated dashboard ledger. |
| Investigation workflow | Existing scoped `/investigations/*` | Principal/investigator reads, investigator notes/actions. Frozen cutoff plus watermark across pages. |
| Evidence preparation | Case packages/actions/verify | Immutable package version/digest, missing requirements, exact review binding, local handoff label. |
| Environment/capabilities | `/v1/local/capabilities` | Local/offline execution only; no external-enabled toggle. |
| Recovery | Case response eligibility/history + confirmed reservation recovery | Principal only, proven-undispatched; uncertain exposure requires authorized host reconciliation. |

Frontend states must distinguish loading, empty, not evaluated, unsupported,
permission denied (401/403), scope-hidden/not found, stale/conflicting version,
transport error and potentially ambiguous write. HTTP 2xx is not settlement; model
advice and case closure are never financial approval. Show local simulation and
offline emulation separately. Escape all notes and evidence text.

Remaining gaps: no tenant-wide cross-principal dashboard, no global operator
reconciliation API, no dedicated principal full-operation detail endpoint (summaries,
approval/evidence and case records are available), no package index endpoint beyond
case history/references, no hosted realtime feed, no production identity or external
source verification. These need deliberate reviewed scopes; do not expose internal
methods to fill frontend gaps. Large histories require paginated sync; loading the
first list page does not imply complete event ingestion.

Phase 10A can consume the documented local surfaces with principal/investigator
separation and typed empty/error states. Phase 10B must retain human review, exact
package identity, safe response restrictions, retention/privacy review and existing
provider blocks. Any real deployment needs independent authentication/security review.
