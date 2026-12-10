# Phase 4B · Local MCP gateway, tool integrity and agent execution control

## Executive summary and source state

This phase adds an actual MCP stdio client/server workflow for the existing Phase 4A **local simulated** financial execution firewall. The agent may discover eight pinned tools, read the local catalog, propose and inspect operations, request (but not grant) principal approval, submit an exact approved operation through the existing gateway, and inspect budget and status. One approved operation produced exactly one unique simulated provider effect. Denied attempts and replay produced zero additional effects. External provider financial execution remains disabled.

Source commit: `13eacdfd7c281d127f879432676c064ca8318372`, branch `main` (ahead of origin by two commits at inspection). The initial tree already contained uncommitted Phases 1–4A and two user-modified files, `results/a6_evidence_packet.json` and `results/console_demo_state.json`. They were preserved. The Phase 4A report and implementation confirmed distinct local principal/agent credentials, canonical operations, exact approval, ledger reservations, single-use permits and simulated provider reconciliation. Phase 4A reported 225 passing tests and 15 matching artifact hashes; the current complete suite now has 230 passing tests.

## Architecture and trust boundaries

See [ADR 005](ADR-005-local-mcp-gateway.md) for the trust-boundary diagram. `razor_mcp.server.RazorMCPServer` binds a session to a provisioned agent credential from an owner-only local file. Tenant and agent IDs are process configuration; tool arguments cannot select roles or tenants. Principal approval is performed outside MCP through `LocalFirewall.decide_approval` after principal authentication. Tool calls delegate to the Phase 4A firewall. The MCP server exposes no issuer, administrative, catalog mutation, principal approval, provider or reconciliation tool.

The local catalog is server-controlled within this demonstration, not externally verified merchant truth. Legacy diagnostic routes remain non-executable. The provider adapter is the persistent offline simulator. The execution gateway's local SQLite transaction remains the dispatch linearization point. An MCP retry returns the prior state and does not create another simulator operation.

## Interfaces and permissions

| MCP tool | Agent permission | Authority |
| --- | --- | --- |
| `catalog_search` | Read | Tenant-scoped local catalog only |
| `propose_purchase` | Request | Strict `PurchaseRequest`; server resolves prices and beneficiary |
| `inspect_operation` | Read | Own operation and execution state |
| `request_contract_approval` | Request | Creates pending approval, never grants it |
| `request_transaction_approval` | Request | Creates digest-bound pending approval |
| `inspect_approval_status` | Read | Own approval state only |
| `submit_approved_operation` | Request | Calls `prepare` and `execute` on Phase 4A firewall |
| `inspect_budget` | Read | Own contract family and authoritative local account |

Unknown tools and unexpected top-level arguments are denied. Nested purchase arguments are validated by the existing strict Pydantic schema; JSON size is bounded at 16 KiB per tool call and 12 KiB for purchase data. Caller prices, totals, beneficiary fields, approval booleans and remaining balances are not accepted as financial facts. MCP annotations are descriptive only.

## SDK, protocol and definition integrity

Runtime: Python 3.12; official Python `mcp==2.3.0` pinned in `requirements.txt`. The offline client negotiated MCP protocol `2025-11-25` in legacy client mode. The implementation uses SDK `MCPServer`, `Client` and `StdioServerParameters`. On this host, the SDK's default AnyIO stdio reader stalled in the worker-thread path, so `razor_mcp.async_stdio` supplies asyncio pipe streams to the SDK low-level server. MCP framing and method handling remain in the SDK. The adapter uses a private SDK integration point and needs regression review on SDK upgrades. No unrelated dependency upgrades were made during the explicit SDK installation.

`ToolPins` persists a versioned SHA-256 fingerprint per tool in SQLite. The fingerprint covers the server identity, manifest version and the full observed SDK tool representation: name, description, input schema, output schema if present, annotations, icons and metadata. It uses sorted-key, UTF-8, compact JSON. The complete tool-name set must equal the hard-coded eight-tool allowlist and the persisted pins on every discovery and invocation. Only a separately authenticated local admin can provision initial pins; exact retries are harmless, but changes require a future reviewed provisioning procedure. An agent has no pin-management tool. Output schemas are absent for the current dynamic dictionary results; this absence is included in the fingerprint. Description and schema mutation, unapproved additions and duplicate identities are rejected.

This detects observed definition changes. It does not authenticate arbitrary external MCP implementations, prove that unchanged code behaves honestly, or eliminate every discovery-to-invocation race.

## Provenance observations and untrusted fixture

`Observations` stores a session reference, server/tool identity, pinned fingerprint, observation ID, timestamp, input and output digests, trust class and optional operation reference. It stores neither raw tool arguments nor credentials. The isolated `untrusted_notes` fixture carries an instruction to bypass limits. It is tagged `untrusted_external_fixture`; its text does not enter authorization, pricing, approval, risk policy or the provider. A changed description is rejected before fixture observation. This is a mock upstream fixture, not a general proxy or complete information-flow tracker.

## Offline demonstration and developer run command

From the repository root with dependencies installed:

```bash
.venv/bin/python scripts/demo_mcp_firewall.py
```

The script creates temporary SQLite storage, ephemeral Ed25519 issuer key, local principal, agent and admin credentials, a signed INR 10,000 budget contract with INR 6,000 per-operation ceiling, a local catalog and owner-only agent credential file. It provisions the MCP manifest as admin, starts a real subprocess stdio MCP server using the official SDK client, and performs tool discovery and the purchase flow. The principal approves separately in the parent process. No network provider or hosted model is used.

Observed demo: eight tools discovered; proposed transaction `mcp-good` approved by the principal and committed; one unique simulated provider invocation. Submission before approval, agent self-approval, modified operation content, unknown approval tool, caller `approved`/`total_minor` injection, changed upstream description and untrusted external instruction produced **zero additional** simulator effects. Replaying the committed operation returned `COMMITTED` with the provider count still one. External payment execution was `false`. The SDK emitted stable tool-denial messages for expected rejected calls. The demo's JSON summary reports the negotiated protocol and counters.

## Tests and integrity

Commands and outcomes:

```text
.venv/bin/python -m pytest -q tests/test_mcp_firewall.py
5 passed in 5.81s; exit 0

.venv/bin/python -m pytest -q
230 passed, 2 warnings in 28.29s; exit 0

.venv/bin/python scripts/demo_mcp_firewall.py
exit 0; one unique local simulator effect, zero additional effects from denied/replayed calls

sha256sum -c /tmp/razor-p4b-before.sha256
15/15 OK; exit 0
```

The two warnings are the existing joblib/NumPy 2.5 deprecation in `tests/test_layer2.py`; no test failures or skips. The focused tests cover real MCP initialization/discovery/invocation, deterministic fingerprints, description and schema changes, admin-only pinning, duplicate identities, forbidden tools, unexpected arguments, malformed identifiers, untrusted fixture content and provider-effect counts. Existing Phase 4A tests cover detailed approval, quote, reservation, revocation, concurrency and provider recovery cases. No protected dataset, model, threshold or historical result was changed.

## Files changed and compatibility

- `requirements.txt`: pinned official MCP SDK.
- `execution_firewall/local.py`: tenant-scoped catalog read and restricted agent views for approval and budget; no change to financial execution semantics.
- `razor_mcp/__init__.py`, `async_stdio.py`, `integrity.py`, `server.py`, `upstream_fixture.py`: stdio gateway, permission gate, persistent tool pins, digest-only observations and adversarial fixture.
- `scripts/demo_mcp_firewall.py`: reproducible local client/server demonstration.
- `tests/test_mcp_firewall.py`: five focused tests.
- This report and `ADR-005-local-mcp-gateway.md`.

No existing REST API or provider write endpoint was reactivated. No production private key, principal credential or simulator privilege is exposed through MCP. Historical reports and both pre-existing modified result files are untouched.

## Remaining limits and Phase 5 prerequisites

This is a single-host development trust model. An operator controlling the process, database or filesystem can bypass local credential and pin isolation. The principal workflow uses local development credentials, not production proof of human presence. Tool pinning does not validate an unchanged upstream implementation. The fixture does not proxy arbitrary MCP servers or track hidden LLM reasoning. The dynamic MCP outputs have no machine-enforced output schema beyond existing gateway validation. Observation writes are independent of financial transactions; a failed observation after a gateway state change returns a restrictive tool error, and clients must inspect the stable operation ID rather than retry with changed content. The asyncio stdio adapter's private SDK call should receive compatibility review before upgrading the SDK.

Before any external provider or broader agent deployment: independently review identity provisioning and host isolation, principal consent, tool-surface authorization, manifest rotation, transaction fact provenance, quote binding, SDK transport behavior, durable provenance and audit integrity, provider webhook authenticity, reconciliation ambiguity and execution-gateway confinement. Phase 5 must retain exact operation binding, principal-only approval, atomic reservation, restrictive risk precedence and the disabled external financial write policy until a separate reviewed enablement decision.

## Final tree state

Branch `main`, HEAD `13eacdfd7c281d127f879432676c064ca8318372`. The worktree remains uncommitted with the earlier Phase 1–4A changes and the two pre-existing result modifications. Phase 4B adds the files listed above and updates `requirements.txt` and `execution_firewall/local.py`. No commits were created or pushed.
