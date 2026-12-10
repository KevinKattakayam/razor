# Interface inventory and MCP capability contract

The primary application boundary is authenticated REST. Existing route paths stay
compatible; Phase 9C adds seven narrow local read/proposal routes. All local routes
are development-only/loopback; legacy console authentication remains distinct.

| Surface | Access / boundary | SDK support |
|---|---|---|
| `/health`, `/v1/health` | Existing public diagnostic health, no financial authority | health via `/health` without credentials |
| `/v1/local/capabilities` | Authenticated local roles | All role clients; actual supported/unsupported types |
| POST `/v1/local/operations` | Agent; catalog proposal only | `propose(Purchase)` |
| POST `/v1/local/invoice-payments` | Agent; signed v3/native invoice kernel | `propose(InvoicePayment)` |
| GET `/v1/local/operations/{id}` | Bound agent only | status |
| GET `/v1/local/operations/{id}/assessment` | Bound agent; advisory/diagnostic | saved observations/risk only, no inference |
| GET `/v1/local/operations/{id}/evidence` | Bound agent or principal | evidence |
| GET `/v1/local/overview/operations` | Agent own operations; principal/investigator scoped principal | bounded summaries; original ledger reservation state |
| POST `/v1/local/contracts/{id}/{revision}/approval-requests` | Agent requests only | contract approval request |
| POST `/v1/local/operations/{id}/approval-requests` | Agent requests only | transaction approval request |
| GET `/v1/local/agent/approvals/{id}` | Bound agent read-only | approval status |
| GET `/v1/local/approvals/{id}` | Principal | exact facts/digests |
| POST `/v1/local/approvals/{id}/decide`, `/revoke` | Principal only | explicit principal client |
| GET `/v1/local/principal/pending-approvals` | Principal only | bounded IDs for exact inspection; expiry rechecked |
| POST `/v1/local/operations/{id}/prepare`, `/execute` | Agent with prior authority/approval; existing kernel | separate reserve and execute |
| `/v1/local/investigations/cases`, `/{id}`, `/timeline`, `/history`, `/response-eligibility`, `/packages/{pid}`, `/verify` | Principal/investigator reads, scoped; agents denied | reader/investigator clients |
| `/v1/local/investigations/sync`, `/cases/{id}/actions`, `/packages`, `/packages/{pid}/actions` | Investigator; versioned/idempotent mutation | investigator only |
| POST `/v1/local/investigations/cases` | Investigator opening from actual scoped operation | existing API; no SDK convenience method yet |
| `/v1/local/investigations/cases/{id}/reservation-recovery` | Confirmed principal only; kernel rechecks | separate principal recovery client |
| `/v1/transactions/evaluate` and legacy `/api` console/evidence/actions | Existing console authentication; diagnostic/original simulations | retained; not repurposed into financial authorization |
| Financial-source ingestion, grants, signed registration, provider selection | Trusted host administrator; no public endpoint | intentionally unavailable |
| Provider reconciliation/retry, webhook inbox processing | Existing internal/operator boundary | no new SDK privilege/API |
| External Razorpay actions and real dispute submission | Restricted/disabled by existing central provider policy | unavailable |

## MCP versions

Existing `python -m razor_mcp.server` retains its eight definitions and pin namespace
`razor-local-firewall`. No historical pins are rewritten. New opt-in entry point:

```
python -m razor_mcp.financial_server --db LOCAL_DB --tenant TENANT --agent AGENT --secret-file OWNER_ONLY_AGENT_FILE
```

The 11-tool v2 namespace is `razor-local-financial-v2`: original catalog search,
purchase proposal, status, approval requests/status, approved submission and budget,
plus `financial_capabilities`, `propose_invoice_payment`, `financial_assessment`.
An administrator must independently pin the exact observed descriptors under the
v2 identity. There is no automatic v1→v2 pin migration or agent pin provisioning.
Changed schema/description/allowlist fails closed before invocation.

Invoice proposal uses the same strict schema/kernel as REST. Agent tool submission
cannot approve, inject trusted evidence, choose providers or override mandates.
Responses distinguish local configuration, server-observed advisory evidence and
local simulated outcomes. No case mutation/export tool is exposed to agents;
investigation privileges require their separate REST credentials. Tool text never
establishes signed authority. Existing diagnostic upstream content stays untrusted.

Actual local stdio integration, descriptor mutation/default-deny and legacy v1
compatibility are covered by focused tests. This is not hosted-agent reasoning or
external provider interoperability validation.
