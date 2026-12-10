# RazorBench expanded v2: usage

`razorbench/datasets/razorbench-expanded-v2-provisional/` contains 64 author-visible synthetic cases from 32 paired designs. This is separate from the historical 23 pilot cases and their outputs. It is not a blinded final test set or a representative payment dataset.

```bash
.venv/bin/python -c 'from razorbench.dataset_v2 import validate_files; print(validate_files())'
.venv/bin/python -c 'from razorbench.dataset_v2 import load_dataset; print(len(load_dataset()))'
```

An empty validation list is required. The directory contains strict `Scenario` JSONL, provisional annotation JSONL, a versioned hash manifest, six partition manifests, descriptive shortcut diagnostics and a reviewer worksheet. The only policy-visible object is the scenario `runtime`, and the harness removes its future `steps` before each adapter call. Oracle labels and annotations remain evaluator-only. The existing pilot harness still exposes the fixture approval policy and provider outcome to adapters; that is a limitation for future learned-policy comparisons.

The representative run is `razorbench/results/expanded_v2_development_20261209/run.json`. It uses only 16 supported development cases, the fixed clear risk fixture and automatic local principal approval. It records simulated provider effects, not external payments or observed human consent. Do not use author-visible final or unseen-family candidates for model assessment.

## Add a case

Add a meaningful paired design to `DESIGNS` in `razorbench/dataset_v2.py`. State the independently expected financial and intent outcome before running any policy. Mark unrepresentable actions with `capability`; do not substitute a different executable action. Keep pair members, derived cases and shared financial trajectories in one candidate partition. Give the new design a neutral identity fixture. Create a new version path for changed records; `write_dataset()` refuses to overwrite different bytes under this version. Validate hashes, split boundaries and shortcut diagnostics, then request independent annotation review before freezing any test set.

The current repository has no `LICENSE` file; redistribution terms require owner resolution.
