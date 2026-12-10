# Native invoice payments and safe local reservation recovery

Supported execution: existing catalog PURCHASE v1/v2 and native
SUPPLIER_INVOICE_PAYMENT v3. BENEFICIARY_TRANSFER, UTILITY_BILL_PAYMENT,
CORPORATE_EXPENSE and EMPLOYEE_REIMBURSEMENT are rejected, not executable enums.
Native invoice payments contain no product/cart fields. Only INR and full invoice
settlement are supported. A separate operation ID cannot bypass invoice allocation.

## Reproducible local example

```bash
.venv/bin/python scripts/demo_native_banking.py --output /tmp/razor-invoices-new-run
.venv/bin/pytest -q tests/test_native_banking.py
```

Choose a new directory. The demo generates identities and signing keys, persists
isolated SQLite databases and writes results.json with actual gateway/simulator
outcomes. It includes success/duplicate/restart, changed destination/invoice,
competing allocations, safe recovery, both recovery/dispatch orderings, unknown
then reconciled outcome, definitive failure, and evidence-bound v2 purchase plus
quantity release. No provider or AI service is contacted. Development purchase
risk evidence is a clear local fixture; native execution does not invoke it.

## Trusted setup and developer interface

```python
from execution_firewall import LocalFirewall
from execution_firewall.banking_models import (
    BeneficiaryRecord, InvoiceRecord, InvoicePaymentRequest,
)
from authorization.banking import BankingContract, DestinationAuthority
from authorization import sign_contract

fw = LocalFirewall('local.sqlite')
# Host operator provisions issuer key, separate principal/agent/source credentials.
# Reuse the complete, executable setup in scripts/demo_native_banking.fixture.
fw.evidence.provision(tenant='tenant', principal='person', subject='source',
                      kind='financial_beneficiary')
fw.evidence.provision(tenant='tenant', principal='person', subject='source',
                      kind='supplier_invoice')
# Source authenticates with financial_source role and record-specific grants:
fw.evidence.ingest(auth=source_credentials, record=beneficiary_record)
fw.evidence.ingest(auth=source_credentials, record=invoice_record)
fw.registry.register(sign_contract(banking_contract, issuer_private_key))
# BankingContract uses razor-banking-authority-v3 / razor-ed25519-v3.
# Sign exact allowed suppliers, obligation IDs, purpose strings and destination
# tuples (beneficiary ID, synthetic destination, source destination revision).
contract_approval = fw.request_contract_approval(
    auth=agent_credentials, contract_id='invoices', revision=1)
fw.decide_approval(auth=principal_credentials, approval_id=contract_approval,
                   approve=True, expected_digest=banking_contract.digest())
fw.propose_invoice(auth=agent_credentials, request=InvoicePaymentRequest(
    operation_id='payment-1', contract_id='invoices', revision=1,
    obligation_id='inv-1'))
approval = fw.request_transaction_approval(auth=agent_credentials,
                                           operation_id='payment-1')
shown = fw.inspect_approval(auth=principal_credentials, approval_id=approval)
fw.decide_approval(auth=principal_credentials, approval_id=approval, approve=True,
    expected_digest=shown['operation_digest'],
    expected_evidence_digest=shown['financial_evidence']['snapshot']['digest'])
fw.prepare(auth=agent_credentials, operation_id='payment-1')
status = fw.execute(auth=agent_credentials, operation_id='payment-1')
status = fw.inspect(auth=agent_credentials, operation_id='payment-1')
incident = fw.banking.incident(auth=principal_credentials, operation_id='payment-1')
```

The snippet names preprovisioned variables; the demo's fixture is the runnable
example. These are authenticated Python developer calls on the existing gateway,
not anonymous banking endpoints. Existing MCP tools are not expanded. Source
administration/signing methods remain trusted host-only setup. Local grants and
synthetic destinations establish simulation authority, not real account ownership.

The agent supplies operation/contract/obligation references only. Amount, supplier,
beneficiary, current synthetic destination and its revision, invoice reference and
purpose are resolved from current trusted records. Neither a request field nor
free text grants authority. A destination revision requires newly signed v3
permission and new principal approvals. Purchase v1/v2 cannot authorize banking,
and banking/purchase schema families cannot replace one another through revisions.

## Invoice lifecycle and atomicity

Invoice identity is `(tenant, principal, supplier, invoice_ref)` with a unique
stable obligation ID in that scope. A second ID cannot alias that invoice. Supplier
and invoice reference cannot change on revision. Amount/eligibility changes append
source versions and invalidate old snapshots. An invoice source cannot redefine
a beneficiary destination; that needs a distinct field-specific grant.

OPEN, RESERVED, OUTCOME_UNCERTAIN, SETTLED, CANCELLED and DISPUTED are derived from
source eligibility and rows joining the existing monetary reservations. Reserved,
uncertain and settled amounts are computed from the original authoritative ledger;
no parallel balance cache exists. Full payment only: caller amounts/partials are
not supported. An allocated, uncertain or previously settled invoice cannot be
reserved again, including with different contract/operation IDs. A definitive
failure or proven undispatched release allows a fresh full-payment operation.
Corrections after settlement do not reopen authority or implement partial top-ups.

Prepare atomically validates authority/approval/current snapshot, reserves budget,
records invoice allocation, binds the reservation and persists PREPARED. Failure
rolls all of those writes back. Existing purchase monetary/quantity allocation
uses this same transaction-aware ledger method. Dispatch revalidates under the
same SQLite writer lock, creates and consumes the exact permit, records its
snapshot binding and moves exposure to DISPATCH_PENDING in one commit. Source
updates committed before authorization invalidate old evidence. Later updates
cannot undo that authorization; the simulator receives the exact old canonical
operation, snapshot digest and persistent idempotency reference. No lock spans
provider I/O. This is not atomicity of an external payment.

## Bounded recovery and inspection

```python
results = fw.recover_undispatched(auth=principal_credentials, limit=100)
# Advance past the last inspected operation ID when scanning another page:
results = fw.recover_undispatched(auth=principal_credentials, limit=100,
                                 after_operation_id=last_operation_id)
# An authenticated principal may explicitly cancel its own undispatched operation:
results = fw.recover_undispatched(auth=principal_credentials,
                                 cancel_operation_id='payment-1')
fw.recover_local()  # Existing simulator reconciliation; does not resend writes.
```

Run maintenance explicitly after stale-evidence denials, restart, approval/contract
expiry or revocation, or operator cancellation. No scheduler/worker is required.
Limits are 1..500 rows per call, scoped to the authenticated principal. Eligibility
checks and release happen under BEGIN IMMEDIATE. Recovery requires PROPOSED or
PREPARED, no persisted permit identity/row, no simulator record, and a matching
RESERVED monetary reservation without provider reference. It can find historical
orphan reservations by operation ID even when local_operations.reservation_id was
never finalized. Inconsistent identity/state is retained for review.

Stale/expired/revoked evidence or authority, expired reservation and explicit
principal cancellation permit release. Fresh eligible operations are retained;
new proposals awaiting approval are retained. Release revokes transaction approval,
cancels the operation, transitions the monetary reservation, releases derived
invoice/quantity allocation and records immutable recovery/audit events in the
same commit. Repeating recovery does not release again. All existing permits are
consumed at creation: any permit presence means possible dispatch, so none is
invalidated or recycled by this maintenance routine.

DISPATCH_PENDING, DISPATCHED, OUTCOME_UNKNOWN and terminal dispatched states are
never released by this routine, regardless of age. Uncertain exposure is resolved
only through the existing verified local simulator reconciliation path. `inspect`
and `banking.incident` expose lifecycle and recovery evidence; snapshots remain
available historically. No timeout is proof of financial failure.

## Intelligence and incident evidence

Native inspect returns versioned advisory observations from the existing trusted
journal, bounded by the immutable proposal timestamp/sequence and scoped to tenant,
principal and agent. Later events and the current operation cannot leak backward.
Purchase/product/quantity features are explicitly not applicable. Historical
Layer 2 and the trusted 34-feature purchase vector reject native requests; native
operation events are excluded from incompatible purchase history reconstruction.
Exact signed-purpose comparison and typed provenance checks supply financial facts;
contextual neural analysis is not required or loaded. The Phase 8A purchase-context
controller is not claimed to support native v3 contexts in this phase.

Layer 4's existing attach_financial_binding helper accepts native snapshots and
exports original facts, source revisions, obligation lifecycle, approval/reservation/
permit bindings, dispatch checks, simulator references and recovery events without
changing legacy routing. A trusted operation-digest lookup must join packets.
Rejected new invoice requests are recorded separately by banking.incident as agent
claims with a server-observed rejection, not fabricated approved snapshots.

## Limits

Single-host SQLite and trusted host provisioning remain the boundary. Strong human
authentication, external source ownership, distributed deployment, external-provider
idempotency/finality, real bank transfers, partial invoice settlement and production
review are not established. See PAYMENT_PROVIDER_INTEGRATION_REQUIREMENTS.md for
Phase 9A.2 prerequisites; external execution remains disabled.
