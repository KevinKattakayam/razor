# Trusted local behavioural features

This package writes a bounded, append-only SQLite observation journal inside the existing authorization, approval and ledger transactions. It exposes **shadow features only**; it does not score risk or grant execution authority. New journal coverage starts when the upgraded service first opens the database. Preexisting activity is reported as incomplete, never as verified zero history.

For an authenticated agent's proposed local operation, use:

```python
from behaviour import TrustedFeatureExtractor
snapshot = TrustedFeatureExtractor(local_database_path).extract(
    tenant='your-local-tenant', operation_id='existing-operation-id')
vector = snapshot['features']  # only these ordered 34 fields are model candidates
availability = snapshot['audit']
```

The default decision point is the recorded proposal event: the current server-resolved proposal facts are included, and prior history stops before that event. Pass an aware `cutoff_at` for historical replay at a later decision point; pass `cutoff_sequence` to include earlier events at the exact same timestamp. Never use a future cutoff as a live decision input. No caller history, label or scenario identifier argument is accepted.

Export an isolated local database into a **new** directory:

```text
python -m behaviour.replay --db /tmp/local.sqlite --tenant your-local-tenant --output /tmp/new-feature-export
```

`vectors.jsonl` contains only the versioned feature vectors. `availability.jsonl` and `operational_index.jsonl` are separate audit files; do not feed them to a model. `manifest.json` records schema/database hashes, dependency versions and Git state. The exporter refuses an existing output directory. See [the dictionary](../docs/upgrade/PHASE_06A_FEATURE_DICTIONARY.md) for formulas and missing values. Run the isolated example with `python -m scripts.demo_trusted_behaviour`.
