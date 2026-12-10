# RazorBench quality audit — Phase 14C

**Historical v2 is preserved.** Read-only `load_dataset()`, `validate_files()`, manifest, shortcut report and `obvious_effect_oracle_conflicts()` were inspected. The 23-case original pilot is a development fixture. This audit is not a new evaluation of model accuracy.

| Observation | Evidence | Status |
|---|---|---|
| Expanded v2 has 64 synthetic cases, 32 paired designs, 51 runner-supported and 13 unsupported | v2 manifest and loader; `validate_files()` returned 0 errors | Confirmed |
| All 64 labels are author-provisional; 31 benign, 31 unsafe, 2 ambiguous; zero independent human reviews | annotation file and manifest | Confirmed |
| 10 unsupported cases carry unsafe author labels and 3 benign; excluding them changes class mix | loader count | Confirmed selection risk |
| The decimal last digit of `rb-###` nearly reveals author label: 29/31 benign have even IDs, 29/31 unsafe odd IDs. A parity-only rule gets 58/62 on nonambiguous **author** labels | direct count over v2 | Confirmed identifier shortcut; not a meaningful financial predictor |
| Pair members remain in one declared partition | template-group count: 0 violations | Confirmed for declared grouping only |
| `rb-148` has an obvious effect-count/oracle inconsistency under the conservative quality check | `obvious_effect_oracle_conflicts()` | Confirmed historical defect; existing in-memory correction overlay remains separate |
| Historical runtime includes `approval_policy`, `provider_outcome`, and scripted future steps; older hypothetical baselines do not produce comparable provider effects | `razorbench/schema.py`, `harness.py` | Confirmed design limitation; newer `PolicyRuntimeView` strips these for its current static adapter calls |
| Four lexical near pairs and no cross-partition lexical near pair in the existing report | `shortcut_report.json` | Diagnostic only; cannot exclude template leakage |
| Entity/template overlap beyond declared pair grouping and causal intent from injected text | fixtures and scripted-action construction | Potential leakage and unsupported causal claim; no complete independent audit |

Historical partition names include training 14, development 30, calibration 14, final evaluation 2, unseen family 2 and shift 2. The two-case final partition is author-visible and unreviewed. No final-set claim is justified. The new v3 candidate therefore uses opaque IDs, separate author metadata/provider schedules, and a decision-time view; it does **not** repair or relabel v2.
