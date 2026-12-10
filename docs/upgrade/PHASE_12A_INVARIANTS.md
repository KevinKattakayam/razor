# Phase 12A security invariant coverage

| # | Invariant | Enforcement and trust boundary | Audit evidence | Status |
|---|---|---|---|---|
| 1–2 | Valid signed authority; no scope expansion or version downgrade | `authorization/registry.py` signature/key and version rules; `execution_firewall/local.py:_contract`, `_require_scope`; trusted issuer key provisioning | Tampered/versioned contract tests; isolated v2 purchase contract denied for invoice | Supported for tested paths |
| 3 | No agent self approval | `LocalFirewall.decide_approval` role check | Isolated `role_denied`; HTTP/SDK tests | Supported |
| 4 | No cross-tenant access | `_load_operation`, approvals, case queries require tenant/principal | Existing SDK/investigation tests; direct invalid credential probe | Supported for tested paths; exhaustive route audit incomplete |
| 5–6 | Approval binds operation/evidence; stale evidence cannot dispatch | Operation digest, `evidence.verify`, approval/reservation/permit checks at dispatch | Existing stale-source tests; P12A-01 shows optional submitted evidence digest | Partially supported; review-binding gap |
| 7–9 | Spend limits; obligation bounds; duplicate invoice prevention | SQLite immediate transactions, ledger and banking allocations | Existing concurrency/restart/duplicate tests; browser 403 baseline | Supported for tested paths |
| 10–11 | Permit single use; retries/webhooks do not double account | Dispatch state transition, journal, webhook idempotency | Existing provider tests; full suite pending | Supported for tested paths |
| 12 | Uncertain exposure cannot be released without lifecycle evidence | Recovery proof and dispatch state checks | Existing recovery/uncertainty tests | Supported for tested paths |
| 13–14 | AI and investigation cannot grant financial authority | Deterministic scope/approval kernel; case service separate | Source inspection and existing controller/case tests | Supported by architecture; targeted bypass not found |
| 15 | No external provider writes in local release | Local simulator, disabled external routes, offline fixture | Probe: 0 provider invocations; browser baseline 0 external requests | Supported for tested configuration |

“Supported” means observed source enforcement and selected regression/negative evidence; it is not exhaustive proof over all interleavings or entry points. Trusted fixture source facts are synthetic. Content digests establish integrity against the selected local source, not factual authenticity.

## Phase 12B coverage update

P12A-01's missing reviewed evidence digest is now rejected by the approval service for evidence-bound positive transaction decisions. `tests/test_phase12b_approval.py` confirms missing, empty and mismatched digests leave approval pending with zero reservations and effects; the matching digest permits the native local invoice path. A valid foreign tenant identity cannot inspect a known operation, and two concurrent principal decisions produce one approval and one `approval_not_pending`. Existing financial interleaving tests remain the coverage for concurrent allocation, dispatch/recovery and provider replay; exhaustive scheduling and all route/object combinations remain unverified.
