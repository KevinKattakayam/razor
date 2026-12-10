# Reproducing existing development checks

Use a checkout containing the reviewed research files and an environment with the documented dependencies. The earlier engineering commit `e27180b` alone predates this research and does **not** reproduce these results. The commands below use `.venv/bin/python` as an example of an already provisioned local environment; a fresh full dependency installation has not been independently validated. No provider credentials, model downloads or external transport are needed. These commands read candidates or use isolated temporary local stores. Keep historical manifests/results intact; do not rerun `build` over an existing candidate or redirect output onto recorded files.

From the repository root, inspect the candidate leakage diagnostic and repeat the development-only B1/B2/B3 smoke:

```bash
.venv/bin/python -m razorbench.research_v3.cli audit \
  --dataset-root razorbench/datasets/razorbench-stateful-v3_1-candidate
.venv/bin/python -m razorbench.research_v3.cli smoke \
  --dataset-root razorbench/datasets/razorbench-stateful-v3-candidate
```

The original v3 smoke should report 16 development episodes, 48 arm runs and 21/16/15 unique effects. It does not run pilot episodes, B2R or a confirmatory experiment. B2R's recorded 15 effects are in `razorbench/results/phase14c2a_v3_b2r_sensitivity.json`. The bounded mechanism projection is repeatable without writing files:

```bash
.venv/bin/python - <<'PY'
from razorbench.research_v3.mechanism_validation import bounded_exploration, development_cases
print(bounded_exploration()['counts'])
print([(x['case'], x['arms']['B2R']['allowed'], x['arms']['B3']['allowed'])
       for x in development_cases()['cases']])
PY
```

Expected counts are `both_allow=4`, `both_deny=90`, `b2r_only=2`, `b3_only=0`. The direct operational native-invoice experiments create synthetic identities and SQLite files under a temporary directory; they remain separate from historical stores. The recorded comparisons are in the two operational parity JSON files. Existing focused tests can be rerun, if needed, with:

```bash
.venv/bin/python -m pytest -q tests/test_research_v3.py \
  tests/test_research_readiness.py tests/test_research_mechanism_validation.py \
  tests/test_native_banking.py
```

The Phase 14C.2B run observed 63 passes. This guide does not imply that a fresh dependency installation, complete operational suite or external payment was rerun in Phase 14F. Check file hashes using the `files_sha256` entries in both candidate manifests and `razorbench/results/phase14c2a_results_manifest.json` / `phase14c2b_results_manifest.json`. The separate `razorbench/reviewer_pilot_v31/file_inventory.json` records pilot delivery hashes.

After **real** independent reviews arrive, preserve each original CSV, merge rows with one header into a new file, then validate structure:

```bash
.venv/bin/python -m razorbench.research_v3.cli validate-reviews \
  --dataset-root razorbench/datasets/razorbench-stateful-v3_1-candidate \
  --partition pilot --reviews /path/to/merged-pilot-reviews.csv
```

Validation does not prove reviewer independence, label correctness or adjudication. Do not lock a gold split or run confirmatory evaluation from this command.
