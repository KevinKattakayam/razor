# Baseline validation record

Date 2026-12-09, commit `13eacdfd7c281d127f879432676c064ca8318372`. All commands were run from repository root. `PYTHONDONTWRITEBYTECODE=1` avoided source-tree cache writes. Evaluations used `/tmp` outputs. No training, simulator generation, provider operation, or existing result rewrite was performed. Shell `python` is unavailable; `.venv/bin/python` is Python 3.12.3. CI uses 3.11 (`.github/workflows/quality.yml:12-18`). Installed notable versions: LightGBM 4.7.0, scikit-learn 1.9.0, pandas 3.0.5, NumPy 2.5.2, pytest 9.1.1, SHAP 0.52.0. Requirements use unbounded lower constraints (`requirements.txt`).

## Executions

| Exact command | Exit, time, observation | Evidence |
|---|---|---|
| `env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -q -p no:cacheprovider` | 0, 4.11 s wall, pytest 3.41 s: **93 passed**, 2 joblib/NumPy 2.5 deprecation warnings. | Execution. |
| `env PYTHONDONTWRITEBYTECODE=1 MPLCONFIGDIR=/tmp/razor_mpl .venv/bin/python -m layer2_detector.evaluate --results-dir /tmp/razor_layer2_audit` | 0; timed repeat to `/tmp/razor_layer2_audit_timed`: **22.69 s**, exit 0; SHAP LightGBM warning. | Execution. |
| `env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m layer3_intent.evaluate --output /tmp/razor_layer3_audit.json` | 0; TF-IDF backend. Timed repeat to `/tmp/razor_layer3_audit_timed.json`: **13.19 s**, exit 0. | Execution. |
| `env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/demo_a6_catch.py` | 0, approximately 15 s; printed five selected A6 examples. This script is read-only; its assertion that Layer 3 “blocks payment” is a demo claim, not payment interception. | Execution/code (`scripts/demo_a6_catch.py:27-106`). |
| `env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m layer1_verifier.batch_runner > /tmp/razor_layer1_audit.log` | 0; completed 50,000 rows. Timed repeat: **9.50 s**, exit 0. | Execution. |
| `env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/check_layer2_regression.py results/layer2_model.joblib` | 0; baseline/candidate same model: precision 0.6719367589, recall **0.5629139073**. Timed repeat: **5.91 s**, exit 0. | Execution. |
| Read-only Python inspection of Parquet/split/model and simple rule baseline | 0, 2.56 s; 500 mandates, 50,000 transactions, 263,544 events; holdout 100 mandates/9,931 transactions/302 attacks; train 400 mandates, no mandate overlap. | Execution. |
| Read-only 100-iteration microbenchmarks of Layer 1, loaded model `score_single`, per-request intent fit/score, assembly | 0, 2.23 s total including imports; medians 0.078, 3.347, 1.745, 0.042 ms; p95 0.098, 6.727, 2.292, 0.059 ms. | Execution; local single-record measurements only. |

The exact inline Python diagnostics were ephemeral and did not write application artifacts. Their formulas and hash values are below. `scripts/demo_a6_evidence_packet.py` was skipped because `:39-42` overwrites the user-modified packet and writes the audit DB. `simulator/run.py` was skipped because `:277-280` overwrites the frozen split regardless of `--output-dir`. `layer2_detector.train` was skipped to preserve the trained model. `scripts/test_razorpay_testmode.py` and live dispute/mandate endpoints were skipped because they can touch provider state.

Timing repeats used the same command with `/usr/bin/time -f 'elapsed_seconds=%e exit_code=%x'` placed before `.venv/bin/python`, stdout redirected to `/tmp/razor_*_audit_timed.log`, and output paths changed only to `/tmp/*_timed`. Their results matched the original runs. The A6 demo and local microbenchmarks were not timed with `/usr/bin/time`; their wall times above are tool-observed or approximate.

## Reproduced metrics and discrepancies

Layer 1 full synthetic batch: **44,542 pass, 5,458 fail** across 50,000 rows. Attack catches: A1 53/224, A2 177/177, A3 264/264, A4 201/283, A5 243/243, A6 24/309. Legitimate false positives **4,496/48,500 = 9.27%**; hard-negative false positives 182/1,940 = 9.38%. V8 cadence caused 4,596 failures. This is a simulated, full-dataset batch, not a frozen-holdout metric; it uses generated history and supplied mandate fields (`batch_runner.py:58-197`). **Execution.**

Layer 2 holdout at threshold 0.5: **PR-AUC 0.6111, ROC-AUC 0.8674, precision 0.6719, recall 0.5695, F1 0.6165**; TN 9,545, FP 84, FN 130, TP 172. A1 5/38, A2 24/24, A3 57/57, A4 38/66, A5 48/48, A6 0/69. Hard-negative FP 6/358. These match `results/layer2_evaluation.md:9-48`. Cost search reports a 0.337 threshold and 1.05% lower assumed cost, but optimizes on the frozen holdout (`layer2_detector/evaluate.py:158-165`), so it is not an unbiased threshold estimate. The markdown itself has an internal precision/FP inconsistency: summary confusion matrix has 84 FP, while cost table uses 86 FP at nominal default; `cost_model.py:99-100` selects the nearest grid threshold, not exactly 0.5. **Execution/code.**

Layer 3 current offline run: **TF-IDF backend, tuned I1 threshold 0.0210; I1 A6 precision 46/46 = 1.0, recall 46/69 = 0.6667; I4 precision 3/8 = 0.375, recall 3/69 = 0.0435.** Committed `results/layer3_evaluation.json` instead says sentence-transformer backend, threshold 0.2705, I1 17/17, recall 0.2464. The current `requirements.txt` does not include `sentence-transformers`; the backend silently falls back (`detector.py:94-105`). These results are not interchangeable. The Layer 3 evaluator only tests I1 and I4 (`evaluate.py:83-95`), not I2, I3, or end-to-end actions. **Execution/code.**

The regression gate's recall 0.5629 differs from evaluator recall 0.5695. The gate filters transactions/events before feature extraction (`scripts/check_layer2_regression.py:20-24`); the evaluator extracts against all tables then filters by mandate (`evaluate.py:90-95`). `features.py:435-505` maintains global token history, so these are not equivalent feature universes. There is no stable shared feature fixture or hash test. **Execution/code/inferred mechanism.**

The exact simple deterministic rule `amount > amount_ceiling OR cumulative_mandate_spend > cumulative_spend_limit OR agent_type != primary_agent_type` on the same holdout produced TN 9,629, FP 0, FN 173, TP 129; precision 1.0, recall 0.4272, AP 0.4446 on the binary rule. It catches A2 24/24, A3 57/57, A5 48/48. This is **not** a deployable baseline: it uses simulator-calculated cumulative spend and assumes authentic fields. It shows much of the model's separation is already encoded in deterministic scope features. **Execution.**

## Artifact and schema checks

`BehavioralRiskModel.load` succeeded; its 45 ordered names exactly match `FEATURE_COLUMNS` (`model.py:242-255`, `features.py:511-536`). Metadata states simulator version/seed and feature-set hash but does not contain the actual ordered names despite `model.save` writing them (`model.py:234-239`); sidecar says “see model artifact feature_names”. Joblib is unsafe for untrusted artifacts and has no signature or content hash verification. Dataset counts match generation metadata. Split has 400/100 unique mandate IDs and no overlap. SHA-256: split `ae8ed6ac1bb80d1cd591fab9514af9641eaefcfa51002318ca8f019eef6789c3`; model `e7474726adcc7e561f40d344c57a0ff4bcafd20947512307750a29a5006b372f`; transactions `b86f1416554c7308eab18bad9d760a37a610f9091dab9d89eab338e24284df69`; mandates `08ccd381c6c92df604957310c542b217b6c6b204e7d61f2dae52eee81b67756b`; events `1013a8c121c1d78c663ad0a00b8bf353240c9946d933d13187d8088d820fde98`. **Execution.**

Latency numbers are warm, process-local microbenchmarks on one synthetic record, not end-to-end HTTP p95, concurrency, cold model load, feature extraction, SQLite, network, or provider latency. Pipeline latency was not safely benchmarked because `pipeline.py:47` writes the existing audit DB; the component numbers should not be summed as an SLO. **Execution/inferred.**

## Reproducibility limits

The large Parquet and model files are ignored by Git and CI skips the regression check when absent (`.github/workflows/quality.yml:19-25`). There is no pinned lockfile, immutable data manifest, artifact provenance/signature, or blind prospective evaluation. The same frozen holdout has already been used for reported model evaluation and cost threshold selection; preserve it as historical evidence, create a separate development set, and reserve a new untouched future set before further tuning. **Code/inferred.**
