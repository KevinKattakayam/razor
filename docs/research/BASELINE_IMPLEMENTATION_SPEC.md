# Research comparison arms

The adapters live only in `razorbench/research_v3/`; the operational gateway has no baseline switch. All executable arms receive the same `DecisionView`, scripted approval event, source facts, operation, allocation state and hidden provider schedule. They run in separate in-memory research states. `run()` records unique synthetic effects and zero external requests. This is a **reference simulator**, not the operational `LocalFirewall` or offline RazorpayX adapter.

| Arm | Implemented research decision | Fidelity limit |
|---|---|---|
| B1 mandate-only diagnostic | Verify signed synthetic authority, lifecycle, identity, operation type, amount, currency and beneficiary scope | Does not model AP2/ACP; deliberately omits obligation, cumulative and approval controls, so not the primary comparator |
| B2 strong stateful | B1 plus separate principal approval for the exact operation, server-side obligation/destination and ordinary current source facts, cumulative monetary and quantity allocation, duplicate-obligation capacity, permit reuse and stable retry identity | Serial research allocation and synthetic source role; not a bank engine |
| B3 evidence-bound | Identical B2 requirements and approval frequency, plus caller-reviewed evidence digest matches the current immutable evidence representation at approval and dispatch | Captures this candidate's incremental binding contrast; operational digest/dependency implementation is richer |
| B4 provenance | Unsupported | Field-level independent source provenance and predeclared response policy absent |
| B5 semantic | Unsupported | Human semantic gold and predeclared advisory response policy absent; no neural inference in this candidate harness |
| B6 full advisory | Unsupported | Compatible point-in-time Layer 2/3 evidence and controlled response policy absent |

The B2/B3 contrast isolates a **nonfinancial source revision or wrong reviewed digest** while holding the principal role, operation facts and ordinary quote freshness constant. It is a development mechanism check, not an efficacy estimate. Evidence revisions that change amount, destination or beneficiary should be caught by B2's ordinary source checks too. Do not count a difference caused by removing standard approval or freshness as an evidence-binding gain. Future adapters must pass a view-field audit and use the same event/failure schedule; unsupported cases remain visible in denominators. A strong B2 with real source revision practices could erase any B3 advantage, which is a valid research result.
