# ADR 001 · Agent-side financial execution firewall

**Status:** Accepted direction. Phase 1 implements diagnostic decisions.

Razor will sit on the agent side of financial execution, checking a canonical operation before releasing it to a payment adapter. A secondary merchant-side mode will verify mandates and evidence. That mode may operate in observation where a merchant lacks payment interception.

Later phases will establish an authenticated principal and trusted authorization registry. Signed structured intent contracts will bind approved constraints to the merchant, payee and proposed order. Integer minor-unit amounts and an atomic spending and exposure ledger will support reservation, commitment and release. Persistent idempotency and replay protection will preserve operation identity through the controlled execution gateway and provider reconciliation. Human approval will bind to the exact transaction and expire or become invalid when it changes.

MCP tool integrity and provenance will inform behavioral and semantic intelligence. Cost-sensitive uncertainty-aware intervention is a research direction. RazorBench will evaluate adversarial and matched benign cases. Payment sandbox adapters and a developer SDK will support integration and conformance.

Open decisions include mandate issuers, canonical encoding and signature format, provider interception contracts, approval expiry and revocation rules, safe timeout behavior, privacy and retention, evaluation populations and costs. Storage libraries, protocol versions and ML algorithms remain open pending measured requirements.
