# Prioritized Phase 12B remediation backlog

1. **P12A-01:** Require a principal's expected evidence digest on positive HTTP transaction approval, including a matching service-level guard. Add a regression for omission and retain stale-source/dispatch checks.
2. Review every local REST, SDK and MCP object reference for tenant/principal scope; add targeted cross-role and cross-tenant tests for any route lacking direct coverage.
3. Independently test concurrent recovery versus dispatch and provider webhook replay with controlled interleavings and persisted exposure assertions.
4. Replace development Basic credentials and process-local controls before any shared deployment; design CSRF protection and audited principal identity binding.
5. Establish trusted-source provenance and external provider sandbox prerequisites; keep external writes disabled until separately authorized and independently reviewed.
6. Obtain a trusted historical audit database copy if possible and compare it with the present mutable file. Do not use the current unkeyed chain as historical authenticity proof.
