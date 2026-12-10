# Evidence-bound local purchase workflow

This is a protected **catalog purchase**, not an executable supplier transfer,
utility bill or bank reimbursement. No banking API or provider writes are enabled.

Run the real local simulator development scenarios (uses existing pytest fixture
builders, ephemeral signing keys, synthetic credentials and SQLite; no mocked
provider result):

```bash
.venv/bin/python scripts/demo_evidence_binding.py --output /tmp/razor-evidence-new-run
.venv/bin/pytest -q tests/test_evidence_binding.py tests/test_execution_firewall.py
```

Always choose a new output directory. Each scenario retains its isolated database
and structured evidence in `results.json`. Do not use real accounts or credentials.

Host operator setup uses `firewall.identities.provision(role='financial_source', ...)`
and `firewall.evidence.provision(tenant=..., principal=..., subject=..., kind=...)`.
Grants are scoped to exact kinds `beneficiary` and `purchase_obligation`. These are
trusted Python setup methods, not agent/HTTP/MCP tools. Enroll a merchant using
`firewall.evidence.enroll(tenant=..., merchant=...)`. Enrollment has no supported
removal; existing unbound operations for that merchant also become restrictive.
Other merchants retain their separate legacy catalog-purchase behavior.

Authenticated ingestion is `firewall.evidence.ingest(auth=source_credentials,
record=FinancialRecord(...))`. Beneficiary record ID equals stable beneficiary ID;
its destination must be a synthetic reference (`synthetic:destination-a`). A
purchase-obligation record ID and operation_id equal the intended operation ID;
amount, INR currency, beneficiary and purpose must match the server-resolved quote
and signed objective. Only eligible, unexpired records support a snapshot.
Updates append a new revision, even when values agree. Invoice/email claims have
no destination authority. There is no generic record-type downgrade flag.

Authentication identifies a locally provisioned source. Operator grants establish
field-specific **local fixture authority**, not bank account ownership. Integrity
is SHA-256 of canonical UTF-8 JSON using existing canonicalization (sorted keys,
compact separators, no NaN, bounded document size). Availability time is server-set;
valid_until is supplied by the authorized source and checked at dispatch. Status
revocation/settlement and every revision supersede old evidence. Verification
method is local operator provisioning only; independent source authenticity and
real-world verification are not implemented.

Use the existing propose → request_transaction_approval → inspect_approval →
decide_approval → prepare → execute sequence. Inspection includes the full local
snapshot and bound digest. Approval may echo `expected_evidence_digest` as well as
the operation digest; mismatches reject. Every protected approval refers to its
persisted immutable snapshot even when that optional echo is omitted. An agent
cannot approve. After any source change, use a new operation and source-authorized
obligation, inspect a new snapshot and obtain fresh principal approval; old
approvals cannot be refreshed by swapping a snapshot.

The immutable binding table joins exact approval, monetary/quantity reservation
and consumed permit to one snapshot. Dispatch validates approval/reservation
bindings in the existing writer transaction, then creates/consumes the permit and
its binding in that transaction. No externally supplied permit is accepted.
Snapshot and source rows cannot be updated/deleted through application SQL;
a host/database administrator can bypass triggers and remains trusted.

`firewall.evidence.export(auth=..., operation_id=...)` exposes historical approved
facts, source revisions/current changes, lifecycle references, rejection reasons
and actual local simulator outcome. `layer4_evidence.financial_binding` attaches
this to an export copy using an explicit operation digest from a trusted lookup;
legacy routing remains unchanged. This is an internal integration, not an incident
submission API. Bind transaction/display IDs through a trusted investigator lookup.

An update committed before dispatch authorization rejects stale evidence. An
update after the DISPATCH_PENDING commit cannot undo an authorized simulator
attempt. No database lock spans provider I/O. Uncertain outcomes retain exposure
and evidence; recovery queries simulator state and never blindly resends.
Pre-dispatch evidence rejection retains any existing reservation; operator-led
safe release is a separate existing ledger action. A race after ledger reserve
but before final prepare binding may retain an undispatched reservation while
leaving the operation PROPOSED; accounting remains consistent, dispatch is denied,
and operator recovery must inspect the ledger by operation ID. This phase does
not claim atomicity of the entire multi-transaction prepare workflow.

No neural/behavioural result supplies authority, and no model loads for this path.
The Phase 8A advisory controller remains separate and read-only.
