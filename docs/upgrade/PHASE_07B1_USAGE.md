# Local semantic shadow comparison

Run from the repository root with the existing virtual environment:

```bash
.venv/bin/python -m semantic_shadow.cli --output semantic_shadow/results/my_new_development_run
.venv/bin/pytest -q tests/test_semantic_shadow.py
```

The command accepts only the separately versioned `development_only` fixture and refuses to overwrite an output directory. It writes `comparison.json`, `manifest.json`, and `SUMMARY.md`. `comparison.json` keeps author-provisional annotations outside the `SemanticInput` passed to a backend. The lexical score is a TF-IDF relatedness value, not compatibility or a financial decision. The neural field explicitly says `unavailable` because no compatible local weights and inference dependencies are installed. No model download, provider call or payment write occurs.

The strict backend configuration JSON schema is [backend_config_schema_v1.json](../../semantic_shadow/backend_config_schema_v1.json). A real local NLI run requires separately approved, pinned and hashed weights and tokenizer artifacts, checked label mapping, CPU latency measurement, and a separate new output path. Do not substitute a different model or TF-IDF score when the requested backend is unavailable.

`from_local_operation(firewall, auth=agent_credentials, operation_id=...)` builds a semantic input from the existing signed registry and authenticated local operation view. It includes only local catalog SKU/category facts; this catalog currently has no ingredient, compatibility, or display-name attributes. A missing property therefore remains missing evidence. The local fixture's richer attributes are explicitly author-provisional research facts and do not expand operational authority.
