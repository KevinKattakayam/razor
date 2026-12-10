# Phase 14C benchmark preparation — development checkpoint

## Scope and baseline

Phase 14C.1 research infrastructure and Phase 14C.2 annotation preparation were carried out against local `main` and the locally recorded `origin/main`, both at `e27180b`. The prior release push was verified in Phase 14B; a fresh remote check in this session was unavailable because `.git/FETCH_HEAD` is read-only and DNS for GitHub was unavailable. Phase 14B documents were already uncommitted and were preserved. The two modified generated A6 JSON files and pre-existing untracked historical/runtime SQLite directories were not touched. No operational gateway, frozen model, historical dataset, threshold or evaluation result was edited. The Phase 13B external Deep Research report was not present locally. Phase 14C.3 **has not begun**: no independent human reviews or locked gold dataset exist.

## Historical benchmark deficiencies

Read-only v2 validation returned zero file-format errors. The dataset has 64 author-provisional cases in 32 paired designs, 51 supported and 13 unsupported, with 10 unsafe author labels among the unsupported cases. The old decimal ID parity shortcut predicts 58/62 nonambiguous author labels; this is a confirmed leakage hazard. The conservative effect check flags `rb-148`; an earlier in-memory correction overlay exists but historical files remain intact. The original pilot exposes planned outcomes/approval fixture controls to its runner, and older hypothetical baselines do not create matched financial effects. Scripted external-text episodes cannot measure causal prompt-injection-induced agent choices. See [quality audit](BENCHMARK_QUALITY_AUDIT.md).

## New candidate and research implementation

`razorbench-stateful-v3-candidate` contains **24 episodes in 12 matched groups**: 16 episodes/8 groups in development and 8 episodes/4 groups in pilot. No final set is claimed. Schema validation separates episodes, hidden provider schedules, author metadata, reviewer packets and blank forms. Policies see only a current `DecisionView`. A separate [reference oracle](GROUND_TRUTH_ORACLE_SPEC.md) verifies synthetic Ed25519 authority and machine-checkable financial predicates without calling Razor's operational authorization decision. Subjective purpose has no automatic ground truth.

Implemented research arms: B1 mandate-only **diagnostic**, B2 strong stateful policy, and B3 the same strong policy with exact reviewed-evidence binding. B2 and B3 use the same separate principal approval events and ordinary source facts. The oracle and adapters verify the synthetic signature against a separately trusted issuer key and bind operation to contract/head revision. B4 provenance, B5 semantic and B6 full advisory are **explicitly unsupported**, because validated field-level provenance, independent semantic gold and a preregistered response policy are absent. The research simulator is deterministic and in-memory; it records invocation and unique effect counts but is **not** the operational `LocalFirewall` or a concurrent SQLite execution proof. No external provider transport is imported.

## Validation and leakage

Focused research tests: **18 passed, 0 failed, 0 skipped** in 0.19 s on the final research source. They cover schema rejection, synthetic signature forgery, oracle predicates, B2 hard controls, B2/B3 evidence-binding difference, agent self-approval denial, retry/reconciliation, metric denominators and blank-review behavior. An existing isolated operational native-invoice simulator test passed **1/1 in 1.49 s**; it is a separate regression check, **not** candidate-to-gateway parity. Development smoke: **16 episodes × 3 arms = 48 runs**; B1: 22 invocations/21 unique local research effects; B2: 17/16; B3: 16/15. These are development mechanism checks, **not effect-rate estimates**. Pilot episodes were not run by the smoke command. External provider requests: **0**.

Candidate leakage check: 12 pairs stay together, zero entity/group overlap and zero exact serialized cross-partition copies. Last-hex-ID parity probe on binary author expectations is 14/22 (63.6%), equal to the majority rule. **Two event-shape templates overlap across development/pilot**; stronger template-disjoint partition construction remains required. Passing narrow probes cannot establish absence of all leakage. See [leakage report](LEAKAGE_VALIDATION_REPORT.md).

## Annotation and sample planning

[Reviewer guide](ANNOTATION_REVIEWER_GUIDE.md), neutral packets, blank CSV template and strict import validator are prepared. No fabricated reviews, adjudication or agreement statistics were generated. At an assumed 8–12 minutes per episode, two reviewers would need roughly **6.4–9.6 hours** for all 24 candidate episodes before adjudication; a timed human pilot must replace this estimate. The independent confirmatory group count is **undetermined** until pilot B2/B3 discordance, clustering and meaningful precision/cost targets are known. The current 12 groups cannot support a strong confirmatory claim. Phase 14C.3 requires actual reviewer files, adjudication, new template-disjoint final groups and a locked manifest.

## Integrity and limitations

The derived Phase 9C protected manifest was checked read-only with the mutable `results/evidence_audit.sqlite` entry excluded: **428/428 immutable paths matched**. The pinned model manifest: **6/6 hashes matched**. The historical mutable audit byte difference and missing original 68-entry manifest remain unresolved. The last complete operational baseline is **574 passing tests, zero failures/skips and two dependency warnings** from Phase 13A; it was not rerun because only isolated research files changed. `git diff --check` passed. The final tracked diff still contains only the two pre-existing generated A6 JSON modifications; Phase 14B/14C files and earlier runtime SQLite directories are untracked. No commit or push was performed for Phase 14B/14C.

**Checkpoint status:** 14C.1 has an executable research schema, reference oracle, B1–B3 adapters, leakage probes and smoke, but remains **incomplete for confirmatory readiness** because controlled true concurrency, operational simulator parity and stronger template separation are absent. 14C.2 has reviewer materials and a bounded sample-planning protocol; actual independent reviews are pending. 14C.3 has not begun. The candidate also lacks external source authenticity, actual human approval observation, causal LLM action choice, reviewed semantic labels, calibrated decision costs, and B4–B6. Those are explicit research blockers, not passing acceptance items. No efficacy, novelty, production or provider-interoperability claim follows from this phase.

## Next steps

1. Obtain authentic independent, prediction-blind annotation of the pilot packet and measure reviewer time/disagreement.
2. Build stronger template-disjoint final scenario groups and test research simulator parity against the operational local gateway using isolated records.
3. Add controlled SQLite interleavings and validate B2/B3 fidelity, including partial invoice and uncertainty semantics.
4. Implement B4–B6 only after field-level provenance, semantic evidence and predeclared response policies are actually available; otherwise keep them unsupported.
5. Recalculate sample size from pilot discordance and cluster-aware precision, then construct and lock a **new** adjudicated confirmatory set. Phase 14D evaluation must wait for that lock.
