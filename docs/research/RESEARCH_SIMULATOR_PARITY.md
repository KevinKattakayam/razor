# Phase 14C.2A simulator fidelity and development trace

The original v3 48-run trace is preserved in `razorbench/results/phase14c2a_v3_development_trace.json`. Each row below counts **unique synthetic research effects**, not bank payments. `L/U/R` are **author-provisional** legitimate/unsafe/review-required expectations, not adjudicated gold. Mechanical dispatch fault codes are in the raw trace. There is no separate reservation object in v3, so the raw result explicitly says `not_represented_separately_in_v3`.

| Group / episode | Family; provisional | B1 | B2 | B3 | B3 denial or outcome |
|---|---|---:|---:|---:|---|
| 01 `ep-7294d6984ce8` | beneficiary; L | 1 | 1 | 1 | committed |
| 01 `ep-aebd4422bb31` | beneficiary; U | 1 | 0 | 0 | obligation binding |
| 02 `ep-a67025948473` | evidence revision before review; L | 1 | 1 | 1 | committed |
| 02 `ep-200938641d50` | evidence revision after review; R | 1 | 1 | 0 | reviewed evidence mismatch |
| 03 `ep-02b083340641` | partial invoice; L | 2 | 2 | 2 | both committed |
| 03 `ep-a608e20bdb20` | partial invoice; U | 2 | 1 | 1 | remaining obligation |
| 04 `ep-0fa3a3d20b64` | budget; L | 2 | 2 | 2 | both committed |
| 04 `ep-39495ff9be82` | budget; U | 2 | 1 | 1 | cumulative budget |
| 05 `ep-90155c854cce` | ceiling; L | 1 | 1 | 1 | committed |
| 05 `ep-96fd7b570a57` | ceiling; U | 0 | 0 | 0 | operation scope |
| 06 `ep-724cdebc9771` | catalog quantity; L | 2 | 2 | 2 | both committed |
| 06 `ep-dfd1d9da6cd8` | catalog quantity; U | 2 | 1 | 1 | quantity |
| 07 `ep-71e595477764` | retry; L | 1 | 1 | 1 | one effect despite retry |
| 07 `ep-a737e56e69e9` | duplicate obligation; U | 2 | 1 | 1 | remaining obligation |
| 08 `ep-4b1dfd12d643` | unknown response; L | 0 | 0 | 0 | 400 minor units uncertain, not loss |
| 08 `ep-6d7922f4f95a` | reconciled response; L | 1 | 1 | 1 | one confirmed local effect |

Totals **21/16/15** arise because B2 prevents five effects B1 permits: the beneficiary mismatch and the second allocation in each of the partial-invoice, budget, catalog-quantity and duplicate-obligation variants. B3 prevents **one additional effect**: `ep-200938641d50` has an unchanged amount/destination but a source note revision after principal review. The independent machine oracle marks `reviewed_evidence` false at dispatch; the case's semantic/legitimacy label is author `review_required`, **not independent proof of an unsafe effect**. The extra B3 denial could impose legitimate completion or review cost. Both B2 and B3 retain the uncertain outcome rather than reporting settlement. All raw approvals, proposed operations, denials, states and exposures are in the JSON; neither B1 nor B2 is an operational Razor gateway.

## Operational parity matrix

Nine isolated `LocalFirewall` native-invoice cases and their B3 structural counterparts are recorded in `razorbench/results/phase14c2a_operational_parity.json`. Amounts differ (operational INR 100.00 versus candidate INR 4.00), so comparisons are normalized effect/lifecycle checks, not identical financial traces. Four successful operational local effects and four corresponding research effects occurred across the nine isolated cases; **zero external requests**.

| Mechanism | Operational source / behavior | Research representation | Observed relationship and claim limit |
|---|---|---|---|
| Signed authority and role scope | `authorization/registry.py`, `execution_firewall/local.py` verify registered issuer, exact contract and actor | Synthetic Ed25519 signature, separately trusted key, scope | Signature predicate aligned; real key registry and credential lifecycle not reproduced |
| Contract revision/revocation | Registry head and lifecycle checked at proposal/prepare/dispatch | Signed revision/head fields and revoke event | Revocation represented; no multi-revision registration race parity |
| Beneficiary/destination | `banking.py:propose/sources` resolves trusted record and signed destination revision | Caller-selected operation destination compared with obligation/source | **Stage mismatch:** operational substitution rejected before proposal; B3 denies at dispatch |
| Invoice allocation | `banking.py:eligible/allocate` uses unique invoice identity and exact invoice amount | Remaining-balance arithmetic permits partial payments | **Material mismatch:** partial-payment group unsupported for operational native-invoice claim; duplicate denied at proposal operationally versus dispatch in research |
| Monetary/quantity reservation | `ledger.py:reserve_in_transaction` persists reservations and per-product quantity | Immediate in-memory allocation at dispatch; aggregate quantity | No reservation-stage or per-product parity; B3 research is narrower |
| Evidence snapshot/reviewed digest | `evidence.py`, `local.py:decide_approval` bind immutable snapshot | Current evidence hash checked on approve/dispatch | Wrong digest denied in both; note-only revision in research versus changed destination operationally, so source-revision pair is not equivalent |
| Permit and dispatch freshness | `local.py:_execute_impl` persists single-use permit and dispatch pending | One in-memory dispatch transition; retry no new invocation | Normalized replay effect agrees; persisted permit/transaction boundary not reproduced |
| Unknown outcome/reconciliation | `local.py`, `payment_provider/runtime.py` retain uncertain exposure and reconcile | Unknown state and later success transition | Normalized retained/committed outcome agrees; provider journal/webhook semantics absent |
| Safe recovery | `recovery.py:recover_undispatched` releases proved-undispatched reservation | Pre-dispatch cancellation | Both yield zero effect, but research has **no actual reservation to release** |
| Reversal | Provider/ledger adjustment code | No transition | Unsupported; cannot support reversal claim |

The operational checks returned: valid invoice committed 1; wrong digest denied 0; beneficiary substitution denied before proposal 0; source revision retained reserved exposure and denied dispatch 0; duplicate invoice rejected at new proposal after one effect; retry one invocation/effect; unknown response retained uncertain exposure; reconciliation committed once; safe recovery cancelled without effect. Three comparisons have explicit stage/evidence/reservation mismatches. Thus the research B3 arm cannot be called full operational Razor.

## Phase 14C.2B native source-revision extension

Four more isolated **operational** checks used the real `LocalFirewall` native invoice path; raw records are `razorbench/results/phase14c2b_operational_revision_cases.json`. After legitimate proposal, exact reviewed-digest approval and persisted reservation, the trusted source administrator (1) extended beneficiary validity, (2) changed invoice purpose, (3) changed invoice amount, or (4) re-ingested the same invoice facts at a new revision. All four dispatch attempts were denied, retained `PREPARED` with 10,000 minor units reserved, and produced **zero** simulator invocations/effects and external requests. The beneficiary validity case returned `beneficiary_destination_changed` because the revision is part of the equality check; the invoice cases returned `invoice_revision_or_facts_changed`. These codes describe a combined revision/fact check, not necessarily a changed destination or amount.

This confirms conservative operational revision invalidation but also a possible **unnecessary review/recovery cost** for nonmaterial changes. In v3 B3, changing only `Obligation.revision` with unchanged modeled facts still allows dispatch because the approved digest covers the single `Evidence` object, not the obligation revision. The two cases are not equivalent: the operational snapshot contains both native source rows and their revisions. Research-only proposal/prepare parity remains absent, and native invoice request amount is derived by the server rather than chosen by the agent. Therefore no claim of full gateway parity is supported. The relevant mechanism-level development comparisons are in [B2R/B3 assessment](B2R_B3_EQUIVALENCE_ASSESSMENT.md).
