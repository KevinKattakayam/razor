# Phase 9C integration decision

The SDK uses authenticated REST exclusively, with separate credential-bearing
agent, principal and investigator clients. It has no server imports, database
access, signing keys, source ingestion, provider configuration or neural dependency.
The existing principal-confirmed case recovery is an explicitly separate client;
operator reconciliation and trusted-source ingestion remain host-only, unsupported
SDK capabilities. No new privileges are invented.

Additive v1 routes expose invoice proposals through the existing kernel, scoped
capabilities, saved advisory observations, source evidence, operation summaries and
pending approvals. Existing purchase/approval/prepare/execute routes remain stable.
Only the server resolves amount/destination; client requests never select a provider.

Use standard-library HTTP with fixed validated origin, verified TLS, redirects
rejected, explicit connection/read timeouts, bounded JSON and no ambient proxies.
Development HTTP requires explicit opt-in and literal loopback. No write retry;
ambiguous writes expose uncertainty and retain the operation identity for status
lookup. Application operation identities and mutation keys remain server-enforced.

MCP v1 eight-tool pins remain unchanged. An opt-in v2 financial server uses its own
server identity and manifest pin scope, adding only capabilities, invoice proposal
and saved assessment. It reuses existing gateway methods, not privileged source,
principal, investigator, recovery or reconciliation tools.
