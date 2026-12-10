# ADR 005 · Pinned local MCP agent gateway

**Status:** Phase 4B local simulation. **Scope:** one independently provisioned agent process, one tenant, one Phase 4A SQLite firewall and simulated provider.

Razor exposes eight agent-safe tools through the official Python MCP SDK over stdio. The server authenticates the agent from an owner-only local credential file at startup; tenant and agent identity are startup bindings, not tool arguments. An admin identity pins the exact observed MCP tool set in SQLite before the agent connects. Every discovery and invocation compares the complete observed tool definitions with those pins. Pins include server identity, manifest version, name, description, input and output schemas when present, annotations and metadata. Unknown, added, removed and changed tools fail closed. The agent cannot provision pins or invoke principal approval, issuer, catalog provisioning, provider or reconciliation operations.

The MCP surface delegates to `LocalFirewall` for catalog resolution, operation proposal, approval request, reservation and simulated execution. It does not duplicate financial policy. A separate authenticated principal workflow makes approval decisions. Operation identity, transaction digest, approval, ledger reservation and one-time dispatch permit retain Phase 4A semantics. The only provider capability is the isolated local simulator. Existing diagnostic and external-provider financial write routes remain non-executable.

```mermaid
flowchart LR
    Agent[Provisioned agent MCP client] --> MCP[stdio MCP server and pinned allowlist]
    MCP --> Firewall[Phase 4A LocalFirewall]
    Principal[Separate principal credential] --> Approval[Principal approval workflow]
    Approval --> Firewall
    Firewall --> Ledger[SQLite authorization and exposure ledger]
    Firewall --> Simulator[Isolated simulated provider]
    External[External MCP text fixture] --> Quarantine[Untrusted observation only]
    Quarantine -. no authority .-> Firewall
```

The canonical pin is SHA-256 over deterministic JSON of the SDK's observed tool model with server identity and manifest version. There is no automatic pin rotation. A changed definition requires an explicit future reviewed administrative workflow. Observations store digests and trust labels, not raw tool arguments or credentials. Mock external content is untrusted; it is never used as approval, issuer authority, catalog price or provider outcome.

This pin detects observed definition changes, not dishonest behavior behind an unchanged definition. The comparison before invocation does not eliminate an upstream discovery-to-call race. This phase provides no general external MCP proxy, transport authentication, production principal authentication, hidden LLM reasoning trace, or proof against a process/host operator with database and credential access. The SDK stdio adapter uses the SDK's lower-level server API with asyncio pipes because this host stalled in its AnyIO worker-thread read path; pinning the SDK version and revalidating that adapter on upgrades are required.
