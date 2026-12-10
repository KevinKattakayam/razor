# Banking provenance shadow checks

From the repository root, run the 18 development-only analytical fixtures against the pinned local CPU model:

```bash
.venv/bin/python -m financial_provenance.cli --output financial_provenance/results/my_new_run --backend local_onnx
```

The output directory must not exist. `--backend disabled` records semantic inference as unavailable and requires no model. The command reads only synthetic, author-provisional banking evidence and makes no financial provider or cloud AI calls. Output includes JSON results, a reproducibility manifest and a short summary. Historical Phase 7B outputs remain separate.

The [evidence schema](schema_v1.json) includes tenant/principal scope, source and revision, normalized fact, verification status, content digest, observation and availability time, validity, dependencies and origin. The [reason dictionary](reason_codes_v1.json) defines every result code. An invoice document, webpage, email, MCP observation, agent claim or model interpretation cannot establish an authoritative beneficiary, account reference, amount, currency or payment lifecycle state merely by claiming to do so. Internal `SourceGrant` construction is a privileged assembly operation, **not** a public API or MCP tool. Even a fixture grant is only a local simulation assumption.

`analyze_local(firewall, auth=agent_credentials, operation_id=...)` reads an authenticated operation and the current local merchant registry. It detects a changed beneficiary after the operation's quote was approved, but only as shadow evidence. It does not alter the approval, reservation, permit or execution path. The local firewall still performs its own dispatch-time quote and authorization checks. Historical merchant revision is not independently recoverable from the present registry; the stored operation quote digest remains the approval-bound reference.

The current gateway is a purchase simulator, not a verified invoice-payment or bank-transfer integration. Therefore invoice payment status, bank account ownership, external document authenticity and real settlement are unsupported. A locally signed contract proves only that the configured issuer signed its bytes; it does not prove the truth of an external invoice. Raw account numbers, credentials and financial histories are not present in these fixtures or exports. `account_ref_digest` can represent an opaque account reference fingerprint but cannot establish ownership by itself.
