# Phase 14C.2A experimental readiness assessment

## Verdict

**Ready for a timed, independent annotation pilot; not ready for confirmatory efficacy evaluation.** The original v3 candidate and recorded 48 development runs remain intact. A separate v3.1 candidate corrects exact event-shape partition overlap, adds pilot-only reviewer materials, and keeps all labels provisional. No final semantic gold set was locked, no Phase 14D experiment was run, and no operational payment code changed.

## What the existing smoke actually shows

The [paired table and parity matrix](RESEARCH_SIMULATOR_PARITY.md) reconstruct every one of the 16 old development episodes and 48 arm traces. B1/B2/B3 unique research-effect totals were **21/16/15**. Five B1→B2 differences are ordinary stateful controls: beneficiary binding, remaining invoice capacity, cumulative budget, quantity, and duplicate obligation. The sole B2→B3 difference is `ep-200938641d50`: a nonfinancial source note revision after approval. B2 dispatches; B3 rejects on reviewed-evidence digest mismatch. The machine oracle records that digest inconsistency, but the case's `review_required` intent label is author-provisional. It is **not** an independently established unsafe financial effect, and B3 may impose legitimate review cost. An explicit B2R source-revision baseline also rejects it: old development effects are B2 16, B2R 15, B3 15. Therefore total effects alone cannot support a superiority claim.

## Operational fidelity and baseline fairness

Nine isolated native-invoice gateway cases were run against B3 structural counterparts. Valid settlement, wrong digest denial, retry, unknown exposure, reconciliation and pre-dispatch cancellation agree on normalized outcome; 4 operational local successes and 4 research local effects occurred across cases, with **0 external requests**. Beneficiary substitution is rejected before proposal operationally but at dispatch in research. A changed beneficiary destination leaves an operational reservation pending while research's note-only revision has no separate reservation. Duplicate invoice is rejected at proposal operationally but at dispatch in research. Operational native invoices require exact invoice amount and one unique allocation; v3 partial-payment episodes use remaining-balance arithmetic and are **unsupported for native-invoice parity**. Reversal, authenticated webhook semantics, per-product quantity and persisted permit equivalence remain untested/unsupported. B2 and B3 share the controls listed in the [fairness matrix](BASELINE_FAIRNESS_MATRIX.md); B3 adds only current reviewed-evidence digest checks in this simplified runner. B2R shows how ordinary source-version binding can erase a purported gain.

## Oracle, schedules and leakage

Independent reference-case tests for signature/key, revision, actor/scope, budget, remaining obligation, quantity, approval/evidence and permit reuse passed. The oracle does not consume operational verdicts, predictions, author labels or future outcomes; semantic intent remains unresolved. A research-only SQLite scheduler tested simultaneous budget/invoice allocation, repeated permit dispatch, both recovery/dispatch orderings, and unknown-outcome reconciliation with actual writer transactions and explicit barriers. One eligible writer won each allocation; one permit/effect existed; dispatch-first retained exposure; recovery-first released it; unknown retained 60 units until a single later effect. This is **not** a proof of all interleavings or operational gateway parity. See [oracle validation](REFERENCE_ORACLE_VALIDATION.md) and [controlled schedules](CONTROLLED_CONCURRENCY_VALIDATION.md).

Old exact cross-partition event shapes were identified. v3.1 has **30 episodes/15 groups**, split 22 development/8 pilot episodes; zero pair, entity and exact event-shape overlap. It still has one shared generic purpose text and **12 near event-shape pairs** at similarity ≥0.8. The ID parity probe on 27 binary provisional author expectations is 19/27, equal to the majority baseline. These checks do not prove general leakage elimination; the pilot partition cannot serve as unseen-template final evaluation. See the updated [leakage report](LEAKAGE_VALIDATION_REPORT.md) and versioned [dataset addendum](RAZORBENCH_DATASET_CARD_V31.md).

## Study and human review readiness

[Sample sensitivity](CONFIRMATORY_SAMPLE_PLAN.md) gives hypothetical 73–304 independent groups for ±5-point paired CI half-width under 5–20% discordance, before cluster/design-effect penalties; approximate 80% power counts are higher. The 15 candidate groups are insufficient. A solo-developer exploratory systems study may be the honest outcome if the annotation effort is infeasible. The [v3.1 reviewer guide](ANNOTATION_REVIEWER_GUIDE_V31.md) and eight-episode pilot packet/template are ready. Two real independent reviewers should time their work, submit separate blinded CSVs, and preserve originals. The merged file can be validated with the documented `--dataset-root ... --partition pilot --reviews ...` command; structural validation is not proof of human independence. No annotations, adjudication or agreement statistics were fabricated.

## Validation, artifacts and status

Machine-readable development outputs are `razorbench/results/phase14c2a_v3_development_trace.json` (original 48 traces), `phase14c2a_v31_development_trace.json` (new 66 development arm runs), `phase14c2a_v3_b2r_sensitivity.json`, `phase14c2a_v31_b2r_sensitivity.json`, `phase14c2a_operational_parity.json`, `phase14c2a_controlled_schedules_v2.json`, `phase14c2a_v31_leakage.json`, and `phase14c2a_sample_sensitivity.json`. `phase14c2a_results_manifest.json` hashes those outputs and both candidate manifests. The original controlled-schedule output is also preserved; v2 records the stronger second-writer-start synchronization. These are development artifacts, not held-out results.

Focused research checks passed **26 tests, zero failures/skips, in 0.41 s**. Six selected local operational tests passed; one HTTP approval test initially failed at socket creation under sandbox restrictions and passed **1/1** on an authorized loopback rerun. The complete 574-test operational baseline was not repeated because operational code was unchanged. The protected **428/428** immutable manifest paths and **6/6** pinned model hashes matched at final handoff. The original audit SQLite still matches the Phase 13A recorded hash; its earlier unexplained historical byte mismatch remains unresolved, and the original 68-entry historical manifest is unavailable. Existing generated A6 JSON modifications and untracked historical/runtime databases were preserved. Local `HEAD` and recorded `origin/main` are `e27180b`; fresh network synchronization remains unavailable. No commit or push was performed.

## Remaining gates

1. Human pilot timing, two independent semantic reviews, adjudication process and annotation import.
2. Operationally faithful native-invoice treatment and comparator, including exact invoice amount, proposal-stage denials, persistent reservation and permit, and source revision semantics; alternatively narrow the claim to the abstract digest predicate.
3. Complete B2/B2R/B3 parity for provider ambiguity, authenticated reconciliation and reversal if those outcomes enter the primary question.
4. Independent final scenario groups with stronger near-template and lexical separation; predeclared cost and effect denominators.
5. Pilot-informed sample size and feasible reviewer budget. Until then, no locked final set, statistical efficacy, novelty or publication claim.

B4–B6 remain deferred: the primary question can be addressed by B2/B2R/B3, and adding unvalidated neural or provenance policies would confound it.
