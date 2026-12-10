# Phase 14C.2B mechanism validation

## Research decision

**Outcome B with C constraints:** under the present single-source threat model, B2R and B3 are substantially equivalent when source revision integrity holds. B3 catches an unversioned content mutation, which is a source-version assumption failure that a strong conventional baseline can address. Operational parity remains too incomplete for a full Razor superiority claim. Continue a bounded **exploratory systems/assurance study**, not a powered comparative security claim or confirmatory run. Preserve the previous Phase 14B protocol; a [versioned amendment proposal](PHASE_14C2B_PROTOCOL_AMENDMENT.md) makes B2R a required comparator and demands a predeclared safety or assurance estimand before any later locked study. No outcome has been selected from final data.

## Evidence

- Historical 16-episode development smoke: B1/B2/B3 effects 21/16/15; B2R 15. Five B1→B2 effects were ordinary stateful-policy denials. The only B2→B3 difference was a post-approval note revision; B2R also denies. These are synthetic effect counts, not unsafe-effect rates.
- [Mechanism comparison](B2R_B3_EQUIVALENCE_ASSESSMENT.md): nine independent predicate cases, 96 bounded states, 4 both allow / 90 both deny / 2 B2R-only / 0 B3-only. The B2R-only states break its source-version assumption. No human label was used.
- [Operational parity](RESEARCH_SIMULATOR_PARITY.md): four additional isolated native-invoice source-revision cases all retained a 10,000-minor-unit reservation and dispatched no effect; the prior nine-case parity result remains intact. Same-facts invoice re-ingestion increments source revision and is denied operationally, whereas v3 B3 does not bind obligation revision independently. This is a material mismatch.
- [Near-template audit](PHASE_14C2B_NEAR_TEMPLATE_LEAKAGE.md): all 12 cross-partition shape-neighbor pairs and the generic purpose overlap are enumerated. Existing v3/v3.1 datasets and their manifests were not changed.
- [Pilot instructions](TIMED_ANNOTATION_PILOT_V31.md): eight existing pilot episodes are ready for two real independent reviewers; no responses or durations exist.

## Fidelity boundary

The operational native-invoice path creates a canonical exact-amount operation from trusted source records, rejects beneficiary/scope and duplicate invoice at proposal, binds immutable evidence, persists reservation/permit and checks source revisions again before dispatch. The v3 runner accepts caller-shaped amount and partial invoice arithmetic, makes most denials at dispatch, immediately allocates in memory and has no separate reservation object. Source-note/format-only changes cannot be expressed by the operational native beneficiary/invoice schemas. The development predicates test the **abstract comparison**, not complete end-to-end operational behavior. Unknown provider response semantics also differ: the research runner records exposure but no hidden effect, so it cannot model "effect occurred but response was lost" as ground truth.

## Limits and next gate

The v3.1 pilot remains a timing/clarity exercise, not a final test set. B4–B6 remain unsupported; they are unnecessary for the B2R/B3 mechanism question. A future strong study needs a preregistered multi-source/version-vector model, exact native invoice and persisted-reservation parity or a deliberately narrower abstract claim, independent groups, human semantic labels, and a feasible sample plan. Current planning sensitivity suggests tens to hundreds of independent groups; the 15 candidates cannot carry confirmatory inference. If review capacity is unavailable, report exact counterexamples and engineering tradeoffs only. No external provider calls, model training, confirmatory experiment, commit or push occurred.

## Validation and artifact integrity

`tests/test_research_v3.py`, `test_research_readiness.py`, `test_research_mechanism_validation.py`, and `test_native_banking.py` passed **63/63** targeted tests in **33.75 s**. The research-only subset passed **30/30** in **4.44 s**. Python compilation and `git diff --check` passed. The complete operational suite was not repeated because no operational source changed; the previous 574-pass result remains historical. The previous nine-case parity run had four operational and four research effects in separate isolated cases; the four newly executed source-revision cases had **zero** simulator invocations, effects or external requests. New raw outputs and their hashes are in `razorbench/results/phase14c2b_results_manifest.json`.

All **428/428** protected immutable paths, **6/6** pinned model files and both v3/v3.1 candidate manifests matched their existing hashes. The original audit SQLite matches the Phase 13A recorded hash; its earlier unexplained historical difference remains unresolved. The original 68-entry historical manifest is unavailable. Existing generated A6 JSON edits and unrelated untracked runtime files were left untouched. Local `HEAD` was `e27180b`; no fresh remote fetch or push was attempted. The [pilot file inventory](../../razorbench/reviewer_pilot_v31/file_inventory.json) hashes the five files to send or use. It records zero independent reviews.
