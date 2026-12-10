# Advisory financial controller

Run the author-provisional, offline development comparison from the repository root:

```bash
.venv/bin/python -m financial_controller.cli --output financial_controller/results/my_new_run --backend local_onnx
```

Use a **new** output directory. `--backend disabled` skips the optional local model. The runner hash-checks the existing Phase 7C fixture and result artifacts, reuses their one already recorded NLI comparison, and makes at most one new local NLI request for a separate hard-denial case. No API, cloud AI or financial provider is called. Results contain component observations and an integrated advisory decision; hypothetical fixture hard-check passes are explicitly labeled and never become executable permits.

`financial_controller.adapters.assemble_local(firewall, auth=agent_credentials, operation_id=...)` builds a read-only context from an authenticated local operation, signed authorization registry, ledger, existing risk disposition, Phase 7C provenance and optional Phase 6B/7B.2 shadow evidence. Call `financial_controller.decide(context, config)` with a validated [configuration](config_v1.json). The resulting `PROCEED_CANDIDATE` is **not** a payment approval. The gateway still requires its own current contract, exact principal approval, reservation, risk decision and one-time permit. This module has no API or MCP tool and never calls `execute`.

The [context schema](context_schema_v1.json), [configuration schema](config_schema_v1.json), [decision evidence schema](decision_evidence_schema_v1.json) and [reason dictionary](reason_codes_v1.json) are versioned. The INR exposure parameters are unvalidated development heuristics, not universal banking thresholds or calibrated risk probabilities. The local purchase gateway is the only faithful execution workflow; invoice, utility, expense and reimbursement cases are offline analytical fixtures. Their source grants and hard-check statuses are author-provisional assumptions.

Layer 4 export: call
`layer4_evidence.financial_advisory.attach_financial_advisory(packet, context=ctx,
config=config, operation_digest=trusted_digest, contract_digest=trusted_contract,
contract_revision=trusted_revision)` after a trusted operation lookup. This returns
an export copy and leaves the original packet and routing untouched. It omits raw
source documents and behavioural payloads; it grants no dispute submission rights.
The internal Python trust boundary applies to both context assembly and export.
