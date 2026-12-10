# Native authorization threat model

The protected boundary is a trusted issuer's signed scope and the registry's current lifecycle. The ordinary diagnostic caller controls proposed transaction facts and any request-supplied mandate, public key, trust flag, approval flag or spending total. Only the server-side issuer key registry and registered contract store supply authorization state.

| Threat | Phase 2 control | Residual limit |
|---|---|---|
| Forged or modified contract | Ed25519 verification over strict canonical contract bytes, unknown key rejection and digest persistence | Compromised issuer signing key can sign new authority. User consent is not established by the signature. |
| Identity or tenant substitution | Signed issuer, key, tenant, principal, agent and audience, plus server-side scoped key lookup and action comparison | Proposed identities are caller claims until authenticated principal binding exists. |
| Trust-root injection | No public key management API. Request-supplied keys and flags are ignored. Local provisioning requires host database access. | Host/file compromise or insecure future admin interface can alter trust roots. |
| Stale authority | Trusted server clock, key and contract validity checks, suspended/revoked/superseded lifecycle state and monotonic revisions | Clock integrity and distributed propagation need production design. |
| Lifecycle bypass | Revocation stored separately from signed content and checked every time. Revoked contracts and keys cannot reactivate. | SQLite is a single-instance development store with no distributed consistency. |
| Duplicate or ambiguous JSON | Strict parser rejects duplicate keys, invalid encoding, nonfinite numbers and oversize documents. Unknown fields fail schema validation. | Other HTTP stacks must use the strict parser for raw signed envelopes. |
| Caller-controlled transaction facts | Evidence labels them unverified. Missing required facts restrict the result. Scope comparison never authorizes execution. | Merchant, payee, cart and amount need a canonical trusted source and provider binding. |
| Cumulative budget bypass | Evidence explicitly reports unresolved cumulative enforcement and execution denial. | Phase 3 needs an atomic reservation ledger and stable idempotency key. |

Private signing keys are ephemeral in tests and the offline demonstration. No production private key is stored by this subsystem or accepted by transaction endpoints. Provider financial write endpoints remain disabled.
