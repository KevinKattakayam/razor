# Razor Python SDK — local financial security integrations

`razor-financial-sdk` 0.1.0 is a synchronous Python 3.11+ REST SDK with **zero runtime
or build dependencies** beyond Python and pip. No model, server database, provider
credential, ML framework or payment SDK is installed on the client. It is not
published to a registry. The complete Razor server still needs its existing dependencies.

## Install and run a local environment

From the repository root, using already provisioned server dependencies:

```bash
python3 -m venv /tmp/razor-sdk-client
/tmp/razor-sdk-client/bin/python -m pip install --no-index --no-deps --no-build-isolation ./sdk
.venv/bin/python scripts/provision_sdk_demo.py --directory /tmp/razor-sdk-local
RAZOR_ENABLE_LOCAL_SIMULATION=1 RAZOR_LOCAL_FIREWALL_DB=/tmp/razor-sdk-local/local.sqlite .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
```

Use a fresh directory. Trusted bootstrap generates synthetic records, public-key
registry and separate owner-only agent/principal/investigator files. It never
prints their secrets. Signing/source credentials are not placed in agent files.
Do not share principal or investigator files with an agent. The bootstrap is trusted
host administration, not an SDK or anonymous financial-source endpoint. Existing
server `.env` credentials are neither required nor displayed by these examples.

The development server resolves prices/invoices and uses its explicit local risk
fixture for purchases. This fixture is not trained fraud analysis or bank validation.
The local API is opt-in, loopback-only and disabled in production mode. Existing
source records establish simulator facts only; no real bank accounts are verified.

## Example A: independent proposal, approval and local execution

1. Request contract approval as the agent:

```bash
/tmp/razor-sdk-client/bin/python sdk/examples/invoice_agent.py --credentials /tmp/razor-sdk-local/agent.json --operation-id invoice-1 --request-contract-approval
```

2. In a separate human-controlled principal process, replace `APPROVAL_ID` with the
returned reference. Inspect the displayed signed financial scope and explicitly
type `APPROVE`. Nothing is decided if you decline:

```bash
/tmp/razor-sdk-client/bin/python sdk/examples/principal_review.py --credentials /tmp/razor-sdk-local/principal.json --approval-id APPROVAL_ID
```

3. Propose the full invoice amount from trusted records, inspect saved advisory
observations/evidence, and request a transaction approval:

```bash
/tmp/razor-sdk-client/bin/python sdk/examples/invoice_agent.py --credentials /tmp/razor-sdk-local/agent.json --operation-id invoice-1
```

4. Repeat principal review for the new transaction approval ID. This time the
operation digest and exact evidence digest are echoed with the decision. Review
beneficiary, destination/revision, invoice, amount, currency, purpose and expiry.
Then execute through the agent interface:

```bash
/tmp/razor-sdk-client/bin/python sdk/examples/execute_agent.py --credentials /tmp/razor-sdk-local/agent.json --operation-id invoice-1
```

Replaying this operation returns its persisted state. A different operation ID
cannot repay the settled invoice. These are scripted clients, not autonomous AI
reasoning. The SDK never performs principal approval as a convenience action.

## Example B: suspicious operation and investigation

Attempting a second operation for the same settled obligation produces a real
restriction and an investigation observation. Changes to trusted beneficiaries
require host administration and new authority; agent fields cannot change them.
Use the separate investigator process:

```bash
/tmp/razor-sdk-client/bin/python sdk/examples/invoice_agent.py --credentials /tmp/razor-sdk-local/agent.json --operation-id duplicate-attempt
/tmp/razor-sdk-client/bin/python sdk/examples/investigate.py --credentials /tmp/razor-sdk-local/investigator.json
/tmp/razor-sdk-client/bin/python sdk/examples/investigate.py --credentials /tmp/razor-sdk-local/investigator.json --case-id CASE_ID --output /tmp/case-package.json
```

The export contains a source-backed financial timeline, per-currency exposure and
missing-evidence/trust limitations. The independent SDK verifier checks artifact
membership/digests and whole-package hash; compare the authenticated export's exact
digest to detect completely rehashed substitution. Integrity is not external
bank authenticity or legal admissibility. Export opens a new file and never
extracts artifact paths or executes financial text.

## Python interface

```python
from razor_sdk import AgentClient, Credentials, InvoicePayment, Purchase, PurchaseLine

# Supply one role's credentials from a protected local source; never log them.
agent = AgentClient("http://127.0.0.1:8000", credentials, allow_local_http=True)
capabilities = agent.capabilities()
proposal = agent.propose(InvoicePayment("invoice-1", "invoices", 1, "inv-1"))
assessment = agent.assessment(proposal.operation_id)
status = agent.status(proposal.operation_id)
# Catalog authority uses separate signed purchase contracts and source records:
purchase = Purchase("purchase-1", "purchase-budget", 1, "office-shop",
                    (PurchaseLine("paper", 1),))
```

There is no caller amount/destination/provider parameter on invoice proposals.
Only INR/full invoice settlement and catalog purchases are executable. Transfers,
utility bills, expenses and reimbursements remain explicitly unsupported.

`assessment` returns existing native descriptive observations or saved purchase
kernel risk disposition. It does not invent a universal score, invoke a neural model
or grant authority. The historical purchase controller adapter is not presented as
a native banking controller. Missing/not-yet-evaluated analysis is explicit.

## Roles and mutations

- `AgentClient`: health/capabilities, scoped summaries, proposal, saved assessment,
  own evidence, approval request/status, reserve and controlled execution. Prepare
  cannot allocate without current independent approval; the SDK cannot issue a permit.
- `PrincipalClient`: exact approval inspection/decision/revocation, pending entries,
  scoped operation summaries and evidence. Pending lists may contain expired entries;
  the kernel rechecks expiry at decision and dispatch.
- `InvestigationReader`: principal/investigator case, timeline, exposure/history,
  package and response-eligibility reads. Agent credentials are rejected by the server.
- `InvestigatorClient`: bounded synchronization, notes/transitions, package preparation
  and exact-digest review/local handoff through existing version/key checks.
- `PrincipalRecoveryClient`: separate explicit confirmed case-linked cancellation of
  proven-undispatched reservations. It cannot reconcile or release uncertain money.
- Operator reconciliation and trusted-source administration remain **host-only**;
  no SDK operator/source method pretends these internal capabilities are REST APIs.

SDK classes organize intent; the server independently checks every actor and scope.
An agent using `PrincipalClient` still cannot approve, even knowing the approval ID.
There is no SDK signing, source enrollment, external provider or external dispute API.

## Financial states, errors and retries

`OperationStatus.locally_committed` means local simulator/offline accounting only.
HTTP 2xx is not settlement. `DISPATCH_PENDING`/`OUTCOME_UNKNOWN` retain uncertainty;
a timeout after any write is potentially ambiguous. Requery the **same operation**,
retain the original request, and seek authorized reconciliation. Never replace its
identity or interpret elapsed time as failure. A proceed candidate is advisory only.

Every POST is sent once. GET transport retries default to zero; `read_retries=1`
or `2` enables bounded 50/100 ms backoff only for ambiguous read transport failures.
Rate limiting/503 and financial denials are surfaced for explicit review, not retried
as payments. The in-memory proposal fingerprint rejects conflicting reuse locally;
server-persisted request comparison protects restart/new-client reuse. Application
operation identity, case request key, provider key, webhook identity and invoice
business deduplication are distinct. No external exactly-once guarantee is claimed.

Structured errors expose `code`, sanitized known `reason_code`, HTTP `status`,
`operation_id` and `uncertain`. Raw server messages, response bodies and credentials
are omitted. See `src/razor_sdk/errors_v1.json`. Legacy 403 errors retain their
original status; recognized reasons distinguish approval/policy/stale/idempotency.
Unknown reasons are withheld. A malformed write response also retains uncertainty.

## Transport, pagination and compatibility

Verified HTTPS is required off literal loopback. Development HTTP needs explicit
`allow_local_http=True` and `127.0.0.1`/`::1`; ambiguous aliases are rejected. No TLS
verification override, proxy inheritance, redirect following or cross-origin
credential forwarding exists. Connection and socket response timeouts default to
3s/10s; responses are bounded to 2 MB, requests to 64 KB, invoice server input to
16 KB. Socket timeout is a per-I/O deadline, not an overall transaction SLA.

List methods accept bounded limits/cursors. Synchronize all operation pages for
large investigation stores. Timeline offset pages require the original cutoff and
watermark; do not view later evidence under an earlier cutoff. Case mutations use
expected versions and stable request keys; 409 requires refetch/review. Review binds
an exact package digest; regenerated packages need new review. Case closure cannot
settle funds, clear uncertainty or restore budget.

The SDK preserves unknown response fields for forward compatibility and validates
critical required fields, operation states/digests and integer monetary fields.
Schemas are intentionally not imported from server packages. HTTP contract tests
compare actual requests/OpenAPI and exercise real network routes. It is a small
synchronous SDK; async clients, production auth, multi-process client persistence
and provider APIs are not implemented.

## Reproduce complete connectivity

```bash
PYTHONPATH=/tmp/razor-sdk-client/lib/python3.12/site-packages .venv/bin/python scripts/demo_sdk_integration.py --output /tmp/razor-sdk-validation
.venv/bin/pytest -q tests/test_sdk.py tests/test_mcp_firewall.py tests/test_execution_firewall.py
```

Adjust the client site-packages path to its Python version, or install the SDK into
a separate target and set PYTHONPATH to it. The full demonstration needs server/MCP
dependencies, unlike client-only examples. It starts real loopback `main:app`, uses
trusted host dependency configuration, disables only startup retention housekeeping,
and uses the actual REST auth/role/kernel methods. It raises development rate limits
for its bounded run and restores host settings afterward. No financial guard is
bypassed. MCP runs over real local stdio with a separately pinned financial toolset.
