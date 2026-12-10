# Phase 14F research evidence inventory

This inventory distinguishes a recorded result from an established scientific finding. All paths are relative to the repository root. Earlier candidate and result manifests remain unmodified.

| Evidence | Location | What it establishes; what it does not |
|---|---|---|
| Original question, invariant, protocol and metrics | `docs/research/PHASE_14B_RESEARCH_FORMULATION.md`, `FINANCIAL_EXECUTION_INVARIANTS.md`, `EXPERIMENTAL_PROTOCOL.md`, `METRIC_DEFINITIONS.md` | Falsifiable intended study and specified local predicates; no formal proof or executed comparison. |
| Historical benchmark audit | `docs/research/BENCHMARK_QUALITY_AUDIT.md` | v2 provisional labels, shortcut and effect-oracle problem; does not repair historical files. |
| Versioned synthetic candidates | `razorbench/datasets/razorbench-stateful-v3-candidate/manifest.json`, `razorbench/datasets/razorbench-stateful-v3_1-candidate/manifest.json` | Hashed 24/30 scripted episodes in 12/15 matched groups; no independent semantic gold or locked final split. |
| Original development traces | `razorbench/results/phase14c2a_v3_development_trace.json`, `phase14c2a_v3_b2r_sensitivity.json` | B1/B2/B3 effects 21/16/15 and B2R 15 on development fixtures; not unauthorized-effect rates. |
| Mechanism enumeration | `razorbench/results/phase14c2b_mechanism_development.json`; `docs/research/B2R_B3_EQUIVALENCE_ASSESSMENT.md` | 96 projected states and conditional counterexamples; no general equivalence proof or actual payment effects. |
| Operational parity | `razorbench/results/phase14c2a_operational_parity.json`, `phase14c2b_operational_revision_cases.json`; `docs/research/RESEARCH_SIMULATOR_PARITY.md` | Nine normalized comparisons and four extra source-revision gateway checks; significant fidelity gaps remain. |
| Controlled local schedules | `razorbench/results/phase14c2a_controlled_schedules_v2.json`; `docs/research/CONTROLLED_CONCURRENCY_VALIDATION.md` | Explicit SQLite interleavings for selected budget/invoice/permit/recovery/uncertainty states; no exhaustive concurrency proof. |
| Leakage diagnostics and sample sensitivity | `razorbench/results/phase14c2a_v31_leakage.json`, `phase14c2b_near_templates.json`, `phase14c2a_sample_sensitivity.json` | Known overlap and hypothetical sample counts; cannot establish zero leakage or actual power. |
| Pilot materials | `razorbench/datasets/razorbench-stateful-v3_1-candidate/reviewer_packets_pilot.jsonl`, `reviewer_template_pilot.csv`; `razorbench/reviewer_pilot_v31/timing_sheet_blank.csv`, `file_inventory.json`; `docs/research/TIMED_ANNOTATION_PILOT_V31.md` | Eight neutral episodes and blank forms; **zero** completed independent reviews. |
| Result integrity records | `razorbench/results/phase14c2a_results_manifest.json`, `phase14c2b_results_manifest.json` | Hashes recorded raw outputs; hashes do not validate simulator semantics or source truth. |

All 428 derived protected immutable paths, six pinned model files, both candidate manifests, both result manifests and five pilot-file hashes matched at Phase 14F read-only check. The original 68-entry manifest is missing; an earlier mutable audit database byte discrepancy remains unexplained even though the current file matches its Phase 13A recorded hash. No evidence of independent human annotation, confirmatory execution or provider payment exists.
