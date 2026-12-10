# Phase 8A — Integrated advisory financial decision controller

## Verification and completion of the existing working-tree implementation — 2026-12-10

This section supersedes prior runtime/test/protection claims below for the current
session. The earlier implementation and historical runs were already present when
this task began; they were preserved. No reset, stash, commit, push, dependency
installation, model download, cloud inference or external payment operation occurred.

Added a narrow Layer 4 export helper in
`layer4_evidence/financial_advisory.py`. It recomputes advice from validated context,
checks explicit trusted operation/contract references, exports structured findings
without raw documents or behavioural payloads, and preserves original liability
routing and the source packet. Tests cover a restrictive original packet alongside
a favourable advisory result and reject a mismatched operation. This helper is an
internal integration, not a public authenticated endpoint. A trusted investigator
lookup remains required to join an existing packet to an operation.

Hardened `financial_controller/engine.py` to revalidate nested mutable payloads at
the decision boundary. Frozen Pydantic models alone do not freeze nested dictionaries.
A mutation now fails digest validation. Corrected `models.py` so an empty verified
fact list is treated as missing evidence; removing authority still yields a hold.
No mandatory kernel, provider, MCP, console or legacy routing code was changed.
Added two focused tests; existing tests remain intact.

Current reproducible run: `financial_controller/results/phase08a_verification_v1`.
All 27 decisions validate against the existing decision schema. Outcomes remain
20 verification holds, 3 proceed candidates, 2 confirmations, 1 clarification and
1 hard denial. The 27 author-expected matches are provisional rule checks, not
independent fraud accuracy. Banking invoice, utility and reimbursement cases remain
offline analyses; the local simulator invariance test commits one operation with
analysis and one without, one simulator invocation each, zero external effects.
The A6 and historical behavioural regression gates remain part of the full suite.
The old behavioural model is a separate historical diagnostic; there is no valid
banking baseline feature vector for these fixtures, so no comparable model score
is fabricated or trusted 34-feature vector fed into it.

Measured controller median/max: **0.347210 / 0.759059 ms**. Shadow fixture
assembly plus analysis median/max: **0.797062 / 24.742368 ms**, excluding model
startup. Local model startup: **856.976825 ms**. Peak whole-process RSS:
**747,064 KiB** (not incremental controller memory). One new local inference,
one reused prior inference case, zero cache hits, zero external AI requests and
zero external provider invocations. No installed storage or dependency changes.
Existing pinned model files match all six provision-manifest hashes.

Focused command `.venv/bin/pytest -q tests/test_financial_controller.py`:
**46 passed in 3.00s**, no failures/skips. Full safe command `.venv/bin/pytest -q`: **404 passed, 0 failed, 0 skipped,
2 existing dependency warnings in 93.48s**. `git diff --check` also passes. Logs and initial/final Git status are saved in `phase08a_verification/`.
Initial/final short status counts are 48/49; the additional visible path is the
new Layer 4 helper. Branch and HEAD remain unchanged.

**Historical hash limitation:** the prior reports reference a 68-entry manifest
stored only at `/tmp/razor-p7c-protected-before.sha256`; neither it nor the prior
75-entry Phase 8A temporary manifest exists in this session. Therefore the prior
68/68 or 75/75 claim below cannot be independently re-established as a complete
historical set. The two surviving historical manifests match **35/35** entries.
The six model file hashes and Phase 7C fixture/result manifest hashes also match.
A new durable `PHASE_08A_PROTECTED_BEFORE.sha256` records **192** existing source,
model, dataset, benchmark, semantic/provenance/controller result and prior-report
files before this session's edits; all 192 match after implementation. This is
session invariance evidence, not a reconstruction of missing historical hashes.
Recovering the original 68-entry manifest is an outstanding acceptance prerequisite.

Added `DISPUTE_INTELLIGENCE_REQUIREMENTS.md`; retained the existing financial
binding requirements and data-dependent conformal research prerequisites. No
Phase 8A.1 enforcement is implemented. Remaining security blockers are trusted
banking-source ingestion and authority, approval/reservation/permit evidence
binding, dispatch-time revision/freshness/concurrency enforcement, authenticated
production isolation and independent review. Advisory holds do not prevent payments.

Session changes: controller engine/models/README, two tests, the Layer 4 helper,
this report, dispute requirements, durable protection manifest, verification logs
and a new results directory. Existing configuration, reason dictionary, schemas,
fixtures, prior results, dependency files and original user modifications remain.

## Executive summary

Implemented a deterministic, hierarchical **shadow-only** controller that combines existing local signed authorization, structured intent, ledger/reservation and risk state with Phase 6B behavioural observations, Phase 7B.2 item semantics, and Phase 7C banking provenance. It recommends an intervention but has no permit, approval, ledger writer or provider capability. It does not change the local execution gateway. Twenty-seven author-provisional development comparisons were executed offline. No financial risk probability, calibrated uncertainty or conformal coverage is claimed.

## Initial state and protected work

Initial branch `main`, HEAD `13eacdfd7c281d127f879432676c064ca8318372`; the working tree was already dirty with previous phases and the two pre-existing modified result JSON files. Phase 7C's [report](PHASE_07C_REPORT.md), [risk fusion proposal](PHASE_08A_RISK_FUSION_SPEC.md), fixture, result, model and 68 earlier paths were verified. The recorded Phase 7C development run had 18 provisional cases: eight conflicting, six consistent-but-unverified, and four missing/stale/unresolved/unsupported; one real local NLI request, zero external calls; 23 focused and 358 full-suite passes. Phase 7B.2 and Phase 6A/6B evidence interfaces were inspected. The 68 previous protected paths plus seven relevant Phase 7C files were hashed into `/tmp/razor-p8a-protected-before.sha256` before changes: **75 entries**. Existing model, benchmark, annotation, threshold and evaluation artifacts were untouched.

## Decision architecture and strict context

The [versioned context schema](../../financial_controller/context_schema_v1.json) records tenant/principal/agent, operation and contract digest/revision, operation type, amount/currency, beneficiary, decision cutoff, source classified hard checks, ledger exposure, approval state and optional versioned provenance, semantic and behavioural envelopes. Each envelope binds the same scope and operation, verifies its canonical payload digest and version, and cannot be newer than the decision cutoff. Provenance's available authoritative facts must match context amount, currency, beneficiary and operation references. Future authoritative cached facts, mismatched contract revisions, cross-tenant joins and malformed or non-finite payloads are rejected. Fixture hard checks and exposures cannot masquerade as local kernel results. This is an internal Python interface, not a caller-provided public decision API; control of the host process remains a trust boundary.

`assemble_local` reads an authenticated local operation, reuses the authorization registry's signature/lifecycle/identity/scope verifier, and inspects existing reservation, account, risk and approval state. It calls Phase 7C `analyze_local` and can consume Phase 6B and Phase 7B.2 shadow evidence. The local operation's merchant, beneficiary, INR amount and digest come from the server-controlled catalog and canonical stored operation. No caller-supplied behavioural history or trust flag enters this path. A missing atomic reservation or risk result stays unresolved. A completed or potentially dispatched operation does not become a fresh proceed candidate on replay. The adapter never calls `prepare`, `execute`, approval mutation or reconciliation.

## Mandatory precedence and advisory semantics

The hierarchy is: (1) existing hard checks; (2) required financial evidence and material provenance; (3) domain-level semantic evidence; (4) descriptive behaviour; (5) exposure-sensitive priority and next action. A `DENY` from signature/identity/lifecycle, structured intent, financial policy or execution restrictions always yields `HARD_POLICY_DENIAL`. Missing or unresolved mandatory kernel checks yield `ANALYSIS_UNAVAILABLE`. Hard checks are never reconstructed from neural scores. A favourable NLI entailment cannot change a denial. Principal approval remains a separate existing requirement.

| Advisory disposition | Meaning |
|---|---|
| `HARD_POLICY_DENIAL` | An existing mandatory gate denied; shadow signals cannot override it. |
| `ANALYSIS_UNAVAILABLE` | Required authorization, risk or reservation state is unresolved. |
| `HOLD_FOR_VERIFICATION` | Material financial conflict, staleness, unsupported or missing required fact. |
| `REQUEST_CLARIFICATION` | Relevant semantic intent remains unresolved or contribution is partial. |
| `REQUIRE_CONFIRMATION` | Soft preference deviation, pending principal approval or a selected descriptive activity indicator. |
| `PROCEED_CANDIDATE` | No observed advisory issue in this context; **not** payment approval or execution permission. |

The [reason dictionary](../../financial_controller/reason_codes_v1.json) supplies text for every controller reason. The [decision schema](../../financial_controller/decision_evidence_schema_v1.json) contains a deterministic decision ID, configuration version, hard check sources, original evidence digests and revisions, missing facts, material issues, correlated origin groups, exposure, explanation text derived from reason codes, review priority and explicit `shadow_only=true`, `new_execution_authority=false`, `actual_external_execution_authorized=false`. Inference logits remain in their source evidence and never become a financial risk probability.

## Evidence sufficiency and exposure

Operation-specific profiles require a verified local beneficiary, amount and INR currency plus the references relevant to the workflow. A supplier invoice additionally needs an authoritative invoice reference, approved purpose and obligation status; utility bills need a bill reference; corporate expenses and reimbursements need expense approval. The present purchase gateway has no verified invoice/obligation/bill/expense registry. Consequently these banking scenarios remain **offline analytical fixtures** and correctly recommend verification even when an invoice claim agrees with local merchant data. Local purchases can be assessed through the existing simulator and require canonical operation/contract references. Optional missing semantic history is visible without automatically becoming a hard denial.

The [machine-readable configuration](../../financial_controller/config_v1.json) uses unvalidated INR-only development parameters: INR 5,000 proposed amount and 80% of remaining authority for high review priority. Uncertain exposure or near-exhausted supported quantity also raises priority. These heuristics affect priority, never hard-policy precedence. They are not universal banking thresholds or expected-loss estimates. Unknown ledger history is reported as unavailable, not zero. Currency and quantity units are validated; no FX or unit conversion occurs.

Phase 7C evidence dependencies and claim origins are preserved. For example, an invoice beneficiary claim, a provenance conflict and a semantic instruction may share one source. The controller lists distinct interpretations and groups copied origins; it does not multiply them as independent risks or assign a score.

## Development comparison and actual observations

The separately versioned [27-case fixture](../../financial_controller/fixtures/development_v1.json) reuses the hash-verified Phase 7C 18-case banking fixture/results, then adds controlled amount/exposure, local-purchase, hard-denial, semantic-unavailable, cold-start and rapid-attempt contrasts. Banking hard-check passes are explicitly **author-provisional hypothetical conditions**, never real signed banking authorization or simulated payment. Nine additional cases are analytical variants; the local adapter is tested separately against real signed local purchase operations. The fixture and run refuse quarantined RazorBench final candidates.

Final [development results](../../financial_controller/results/development_v1_4/) include deterministic-only, behavioural-only, semantic-only, provenance-only and integrated columns. Component baselines are observations, not alternative executable gateways:

| Component / integrated | Observed development distribution |
|---|---|
| Deterministic only | 26 hypothetical fixture passes; 1 denial |
| Behaviour only | 1 fixture rapid-attempt observation; 1 separate cold-start case; otherwise unavailable |
| Semantic only | 22 unavailable, 3 unresolved, 1 supported fixture, 1 preference-deviation fixture |
| Provenance only | 15 consistent-but-unverified, 8 conflicting, 1 each unsupported/missing/stale/unresolved |
| Integrated | **20 verification holds, 3 proceed candidates, 2 confirmations, 1 clarification, 1 hard denial** |

The 27/27 matches to author-provisional recommendations are **not a performance estimate**: recommendations were authored against the design rules, labels are not independent, and several banking cases share a fixture. In the correct supplier case, deterministic hypothetical scope passes but an unverified invoice reference and obligation status cause a verification hold. A substituted beneficiary adds a material conflict. The changed-amount and stale-source cases preserve their Phase 7C reasons. An ambiguous local-purchase fixture requests clarification; a soft preference fixture requests confirmation. A cold-start fixture may remain a proceed candidate with an explicit history-unavailable reason; unusual activity alone is not declared fraud. An actual prior NLI contradiction from Phase 7C was **reused**, not rerun. One **new real local ONNX request** produced general NLI entailment for matching expense-purpose sentences in the hard-denial case; the semantic domain result remained unresolved and the hard denial prevailed. No neural score was interpreted as consent, account ownership or calibrated risk.

The same supplier evidence at INR 2,500 and INR 8,000 kept `HOLD_FOR_VERIFICATION`; the latter was assigned high review priority by the explicit INR development parameter. INR 3,000 of uncertain exposure also raised priority without changing disposition. `PROCEED_CANDIDATE` in three offline local-purchase contrasts is advisory; it did not create an approval, reservation or provider effect. No author-provisional expected label was changed after seeing results.

## Performance, shadow invariance and validation

Final run manifest records median controller-only latency **0.198 ms**, maximum **0.456 ms**; median full shadow fixture assembly/decision latency **0.668 ms**, maximum **19.569 ms** including the one new NLI call. Loading the optional pinned local model took **757.393 ms**; peak whole-process RSS was **747,608 KiB**, not incremental controller memory. One prior neural evidence item was reused; one new local inference request, zero cache hits, zero cloud requests and zero external financial provider invocations. No additional dependency or model storage was introduced. With `--backend disabled`, the same deterministic controller still ran with zero neural requests and zero provider invocations.

A focused local regression prepared an authorized, principal-approved purchase, read controller evidence, and confirmed SQLite bytes and simulator count unchanged by analysis. That operation committed once through the existing gateway. An otherwise equivalent second purchase without controller analysis also committed once; each had the same simulated terminal state and actual external execution remained false. After the first operation committed, new shadow analysis returned `ANALYSIS_UNAVAILABLE` rather than suggesting a fresh dispatch. This comparison establishes local simulation invariance for the tested flow, not universal bypass prevention.

Focused `.venv/bin/pytest -q tests/test_financial_controller.py` → **44 passed**. It covers hard-check precedence across all four gates, approval separation, cross-scope/revision/future rejection, payload tamper, monetary validation, missing and unverified evidence, correlated origins, exposure priority, cold start, backend-disabled operation, deterministic repeatability and local gateway invariance. All 27 final decision records validated against the decision JSON Schema. Full `.venv/bin/pytest -q` → **402 passed, 0 failed, 0 skipped, two existing joblib/NumPy deprecation warnings**, 135.83 seconds. Protected `sha256sum -c /tmp/razor-p8a-protected-before.sha256` → **75/75 matched**.

## Files changed, limits and next phase

Added `financial_controller/{models,engine,adapters,build_fixtures,cli,config_v1.json,context_schema_v1.json,config_schema_v1.json,decision_evidence_schema_v1.json,reason_codes_v1.json,README.md}`, the versioned fixture/results, `tests/test_financial_controller.py`, this report, and [financial evidence binding requirements](FINANCIAL_EVIDENCE_BINDING_REQUIREMENTS.md). No existing authorization, ledger, execution, MCP, model, threshold or provider route was modified. Earlier exploratory controller run directories were preserved; v1.4 is final. No new dependencies.

**Phase 8A.1 enforcement prerequisites:** independently authenticated financial source ingestion; field-specific authority verification; versioned evidence snapshots; canonical binding of beneficiary/account fingerprint, invoice, amount, purpose and relevant semantic attributes to operation, approval, reservation and permit; dispatch-time source revision/freshness rechecks; concurrent update/revocation semantics; stale-cache invalidation; verified provider idempotency and recovery; targeted security review. The [requirements document](FINANCIAL_EVIDENCE_BINDING_REQUIREMENTS.md) defines the boundary. Current provenance and semantic evidence cannot block execution, and no present banking invoice/payment workflow is represented as executable.

**Conformal research readiness:** a future target could be an intervention set or error bound at a specified benign-completion and review-cost regime, compared with this transparent heuristic. It requires independently sourced, consented transaction trajectories; adjudicated separate labels for hard violations, intent incompatibility, review outcomes and provider outcomes; predeclared tenant/principal/time/attack-family separation; calibration strata with adequate independent groups and finite-sample resolution; and an untouched final evaluation. Exchangeability is doubtful under distribution shift, adaptive agents and correlated repeated operations. The current 64 synthetic RazorBench cases and 27 author-visible controller fixtures cannot support coverage or calibrated financial-risk claims. No conformal procedure was implemented.

## Final Git status

Branch and HEAD remain `main` / `13eacdfd7c281d127f879432676c064ca8318372`. The pre-existing dirty tree and both modified historical result JSON files remain; final `git status --short` has 48 top-level entries, including untracked `financial_controller/` and `tests/test_financial_controller.py`. No reset, stash, commit or push occurred.
