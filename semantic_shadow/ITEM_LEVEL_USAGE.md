# Item-level semantic shadow analysis

Run from the repository root with the existing virtual environment:

```bash
.venv/bin/python -m semantic_shadow.item_cli --output semantic_shadow/results/my_new_run --backend local_onnx
```

The output directory must be new. Use `--backend disabled` when the optional local model is absent. This command reads the separate development fixtures and writes item evidence, a manifest and a short summary. It never calls a financial provider. The original 28-case Phase 7B.1 comparison is preserved.

The pinned optional model is `cross-encoder/nli-deberta-v3-xsmall` at revision `a150876415327c80daeff35ca6f68f5ed8cf5c24`. Put only the six files listed in [model_provision_manifest_v1.json](model_provision_manifest_v1.json) under `semantic_shadow/model_cache/xsmall-avx2/`, preserving the `onnx/` subdirectory. After explicit local provisioning approval, install the CPU-only optional dependencies with `.venv/bin/pip install -r semantic_shadow/requirements-onnx.txt`. Loading verifies every artifact hash, label mapping and ONNX input/output signature; ordinary application startup and tests do not download files. Model files are ignored by Git. Test with:

```bash
.venv/bin/pytest -q tests/test_item_semantic_shadow.py
```

`analyze_local(firewall, auth=(tenant, agent, secret), operation_id=..., backend=model)` inspects an existing authenticated operation and signed contract, then reads versioned local semantic facts as of the operation's observation time. Local catalog facts must be provisioned by trusted local setup before the operation using `LocalSemanticCatalog.provision`. This is a development-only internal interface. It does not grant execution permission or mutate approval, reservation or provider state.

The English requirement grammar is intentionally narrow. Unsupported language and missing facts become `UNRESOLVED`. Typed local facts produce deterministic comparisons; NLI is advisory for a narrow functional-claim example, and even entailment cannot prove provider or device compatibility. A `remote_api` mode exists only as an explicit unavailable selection: no cloud provider, key, billable request or transaction-data transfer is configured. The local catalog describes synthetic simulation facts, not independently verified merchant data.
