# Phase 12B security remediation and bounded verification

## Summary and original finding

P12A-01 was a low-severity approval review-binding weakness: a principal HTTP transaction decision returned 200 and `approved` when the caller supplied the operation digest but omitted the reviewed evidence digest. The Phase 12A report and original reproduction remain available. Phase 12B changed the approval service to require a caller-supplied digest whenever the applicable transaction has bound financial evidence. The server compares it with the snapshot verified within the existing SQLite write transaction. Contract approvals, negative decisions and transactions without required evidence retain their prior semantics. No new hashing scheme was introduced.

## Before and after

Before: isolated HTTP positive approval without `expected_evidence_digest` returned 200; no financial effect occurred. After: the same request returns 403 `approval_evidence_digest_required`; empty and mismatched digests also fail, leaving the approval pending and producing no reservation, permit or effect. A matching reviewed digest approves and permits the existing native invoice reservation and local simulated settlement. The browser already submits the digest from the displayed principal approval record. The SDK forwards an explicitly supplied digest and now rejects an empty one; it never silently refreshes evidence. The service remains authoritative for omitted digests. Direct fixture helpers and local purchase examples were updated to inspect and pass their reviewed digest. This changes the direct service contract for evidence-bound positive decisions; callers omitting the digest must update.

## Object scope and concurrency

`tests/test_phase12b_approval.py` uses a second valid tenant identity to request a known foreign operation; access is denied. An agent cannot decide a principal approval. Two concurrent principal decisions for one pending approval produce one `approved` and one `approval_not_pending`, with one approved row and no reservation or provider invocation from approval alone. The transaction boundary is `BEGIN IMMEDIATE` before approval lookup, evidence verification and decision persistence. Existing focused banking/provider tests cover distinct invoice IDs, allocation, permit replay, webhook replay and recovery-versus-dispatch; this phase did not reproduce a new financial correctness defect. The bounded checks do not establish exhaustive interleaving or route coverage.

## Finding closure and effects

The machine-readable [findings inventory](phase12a_findings.json) retains original P12A-01 evidence and appends its Phase 12B status. Closure: **remediated and verified** in the bounded API, service, SDK and browser paths. New confirmed findings: **none** in this bounded remediation. The negative approval probes produced **0 financial effects**; the corrected positive invoice path produced **1 local simulated effect**. External provider requests: **0**. Provider execution and external dispute submission remain disabled.

## Validation and protected data

Focused approval/native/evidence tests: **69 passed in 68.02 s**. One full safe suite: **574 passed, 0 failed, 0 skipped, 2 existing joblib/NumPy warnings in 348.90 s**. Isolated Chrome invoice, catalog, principal approval, case/evidence and A6 workflow: pass, with 2 local effects, 0 browser errors and 0 external provider requests. SDK/MCP regressions passed in the full suite; separate MCP live communication was not rerun. The 428 immutable artifacts and six model hashes matched after validation. A final malformed-digest case was added after the full run; its focused file passed **2 tests in 4.11 s**. The complete suite was not repeated for that test-only addition. The historical mutable audit SQLite mismatch remains unexplained; its unkeyed chain does not prove historical authenticity. The original 68-entry historical manifest remains unavailable. Initial branch `main`, commit `13eacdf`, dirty tree with 85 status entries; all prior user changes were preserved. Final status: 86 dirty-tree entries on `main`; original audit and A6 state hashes remained unchanged.

## Release boundary and Phase 13A

Local release readiness depends on the final validation below. External sandbox and production remain blocked by development authentication, external provider interoperability, trusted-source provenance and independent security review. Phase 13A should evaluate the complete frozen synthetic methodology and a separately consented real-traffic study plan; it was not begun.
