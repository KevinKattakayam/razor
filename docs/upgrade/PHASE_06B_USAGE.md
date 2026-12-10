# Phase 6B local behavioural analysis

This is a read-only development tool. It reports descriptive observations from the trusted Phase 6A journal; it does not score fraud, change a payment decision, or authorize execution. Use the project virtual environment and an isolated local SQLite fixture.

```bash
.venv/bin/python -m behaviour.cli demo --output behaviour/results/my_new_phase06b_run
.venv/bin/python -m behaviour.cli quality --vectors behaviour/results/my_new_phase06b_run/feature_export/vectors.jsonl
.venv/bin/python -m behaviour.cli inspect --db /path/to/local.sqlite --tenant demo --operation operation-id
.venv/bin/python -m behaviour.cli analyze --db /path/to/local.sqlite --tenant demo --operation operation-id
```

The demo refuses an existing output directory. `inspect` returns the 34-feature `razor-trusted-behaviour-v1` vector. `analyze` returns versioned observations and method availability states. `--output` on the inspection commands writes a new JSON file and refuses to overwrite one. A Phase 6A feature export does not include the journal database, so individual operations cannot be reanalyzed from `vectors.jsonl` alone. Use `quality` to inspect an exported set of vectors.

The five methods are `none`, `fixed`, `median`, `mad`, and `sequential`. Median needs five prior same-currency proposals and MAD needs eight with nonzero dispersion. These counts and the fixed indicator levels are illustrative development settings, not validated risk thresholds. A high amount deviation can describe an authorized purchase. See [the phase report](PHASE_06B_REPORT.md) and the [34-row suitability matrix](phase06b/feature_suitability_matrix.csv) for formulas, source limits, and observed fixture ranges.
