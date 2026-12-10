# Financial execution consistency invariant (proposal, version 0.1)

**Status:** a specification derived from release commit `e27180b`; no machine-checked proof. Scope is one local SQLite authority store and synthetic/offline providers. A digest proves correspondence to recorded bytes, not that a supplier's claim is true.

Let state `S` contain tenant `t`, principal `p`, agent `a`, registered issuer key `k`, signed contract `C=(id,revision,scope,limits,validity)`, canonical operation `O`, obligation `B`, beneficiary/destination record `D`, evidence snapshot `E`, principal approval `A`, budget and quantity accounts `L`, reservation `R`, permit `P`, provider request identity `J`, and outcome observations `Y`. All monetary amounts are integer minor units in one currency. `H(x)` is the repository's canonical digest; it is not an origin authentication mechanism.

Define `Consistent(S,O)` as the conjunction of:

1. `Signature(C,k) ∧ RegisteredActive(k,t) ∧ Head(C.id)=C.revision ∧ Active(C) ∧ ValidAt(C,now)`.
2. `O.(t,p,a,contract_id,revision)` equals `C.(t,p,a,id,revision)` and `Scope(C,O)` holds for operation type, supplier/merchant, beneficiary, product, destination revision, amount, currency and applicable quantity.
3. `Canonical(O)` uses server-resolved invoice/catalog facts; `B` and `D` are tenant/principal scoped, eligible, current, and their identifiers, amount, currency, destination and revisions agree with `O`.
4. `E.operation_digest=H(O)`, its recorded digest verifies, its required source revisions equal current trusted-store revisions, and every required source is valid at dispatch. `SourceAuthority(E)` means an authenticated, field-appropriate local ingestion role, **not factual truth**.
5. `A` is an unexpired, approved decision by authenticated principal `p`, for the exact contract revision and `H(O)`. Where evidence is required, the caller supplied `ReviewedDigestInput(A)=H(E)` and the server verified it in the approval write transaction. The input digest is checked, not persisted as a separate approval column; approval and reservation evidence bindings reference `H(E)`.
6. The reservation references `H(O)`, `H(C)`, amount, currency and operation identity; its state is `RESERVED`. The atomic allocation keeps `committed+reserved+uncertain ≤ ceiling` and applicable product quantities within their limits; invoice identity has no other active/committed allocation.
7. A permit is newly created once for `(t,O.id)`, binds `A`, `R`, `H(O)`, `H(C)` and `H(E)`, and the operation, contract, approval, reservation and evidence remain valid at the dispatch check.

The **dispatch authorization rule** is `DispatchAuthorize(S,O) ⇒ Consistent(S,O) ∧ AtomicCommit(P, R→DISPATCH_PENDING, O→DISPATCH_PENDING, A→consumed)`. This is a safety obligation on the implementation, not an assertion that every logical predicate has been formally proved. `BEGIN IMMEDIATE` serializes competing writers to the same SQLite file. The commit of permit/dispatch-pending state is the local dispatch authorization linearization point. Earlier distinct points are approval decision commit, reservation/allocation commit, and provider outcome reconciliation commit.

| Transition | Guard | Locally durable result |
|---|---|---|
| `Propose` | Authenticated agent, applicable signed authority, server-resolved facts | Canonical proposed operation and required evidence snapshot |
| `Approve` | Separate authenticated principal, eligible pending decision, exact reviewed digest where required | Approved decision for that operation and snapshot; no financial effect |
| `Reserve` | Approval and current evidence valid; atomic budget, quantity and obligation allocation | Reserved exposure and obligation/quantity allocation |
| `AuthorizeDispatch` | All applicable predicates above rechecked in one writer transaction | Single permit, consumed approval, dispatch-pending reservation and operation |
| `ObserveOutcome` | Bound local simulator or authenticated offline provider observation | Committed, failed or uncertain state according to verified observation |
| `Reconcile` | Valid nonconflicting outcome identity and mapping | Idempotent financial state adjustment and retained audit history |
| `RecoverUndispatched` | Proof of no permit or provider record, eligible pre-dispatch state | Released reservation and cancelled operation, if applicable |

`DispatchAuthorized` does **not** imply `ProviderInvoked`, `FinancialEffect`, or `Settled`. Provider I/O occurs after the dispatch transaction commits and outside its lock. A stable request identity and persisted journal constrain retries. A simulator effect is `EffectLocal(O,J)` only when the local simulator records its unique effect. `ConfirmedSettlement(O)` requires a validated success observation applied once to the ledger; `Uncertain(O)` retains outstanding exposure when a request or response is ambiguous. Reconciliation must bind event/provider identity, `H(O)`, amount and currency and reject conflicting replays. A reversal is a compensating observation and does not automatically restore signed authority.

`RecoverUndispatched(S,O)` is permitted only when the operation is still `PROPOSED` or `PREPARED`, no permit or provider record exists, reservation identity is consistent and the same SQLite writer transaction excludes a competing dispatch. Age, case closure or an error response alone cannot prove nondispatch. `RELEASED` is forbidden for potentially dispatched/uncertain exposure. These properties apply to the local single-host store and offline fixtures. External settlement, distributed consistency, provider honesty, issuer governance and source authenticity require new assumptions and validation.

The implementation contains a deliberate research gap: advisory semantic coherence is not a mandatory conjunct of `DispatchAuthorize`. A signed, evidence-consistent but intent-mismatched operation can remain an advisory finding; the study must measure this separately rather than claim deterministic prevention. Purchase flows can use v1 free-text or v2 structured authority with different hard constraints. Native invoice flow requires banking authority. The formulation must be instantiated per operation type and contract version.
