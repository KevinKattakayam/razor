# Financial investigations: local SDK and authenticated API

This module persists real local investigation cases, evidence observations,
classification policy fingerprints, workflow actions and package versions in the
existing gateway SQLite file. It adds no model/API dependency, payment authority
or external submission. Existing Layer 4 packets/console simulations remain intact.

## Reproduce and verify

```bash
.venv/bin/python scripts/demo_investigation.py --output /tmp/razor-investigations-new-run
.venv/bin/pytest -q tests/test_investigation.py tests/test_layer4.py
.venv/bin/python -m layer4_evidence.investigation /tmp/razor-investigations-new-run/duplicate_package.json --expected-digest DIGEST_FROM_AUTHENTICATED_EXPORT
```

Choose a new directory; the demonstration retains isolated SQLite databases and
JSON packages/results. A6 diagnostic evidence is reused without inference. The
existing A6 artifact has pandas NaN missing fields: import converts only non-finite
legacy fields to null, records their paths and leaves the original untouched.
These diagnostic imports are unverified advisory records, never financial truth.

## Provision and use

```python
from layer4_evidence.investigation.models import ActionRequest

fw.identities.provision(tenant='tenant', subject='investigator', role='investigator',
    principal='person', secret=locally_generated_investigator_secret)
svc = fw.investigations
svc.sync(auth=investigator_credentials, limit=100)
cases = svc.list_cases(auth=investigator_credentials, state='OPEN', limit=50)
case = cases['cases'][0]
detail = svc.detail(auth=investigator_credentials, case_id=case['case_id'])
svc.action(auth=investigator_credentials, case_id=case['case_id'], request=ActionRequest(
    expected_version=detail['case']['version'], request_key='triage-1',
    action='TRANSITION', target='TRIAGED', reason='Review the exact source revision'))
```

Identity provisioning remains trusted host setup. Investigators are scoped to the
identity's tenant and principal, not a body-supplied merchant/tenant. Principals may
read their cases and explicitly request existing safe reservation recovery. Only
investigators may edit case workflow, notes, assignment, findings and review. Agents,
source credentials and unrelated investigators cannot access cases. Development
credentials do not establish production authentication or independent human review.

### Automatic event collection

`sync` is a bounded, idempotent processor over existing persisted application records.
List API calls process the first scoped page automatically; explicitly process
successive pages with `next_operation_cursor` as `after_operation_id` for larger
histories. This is pull-based outbox processing, not an inline dependency of payment
execution. No observer exception can turn an advisory case into payment authority.

Native rejection/journal records, actual ledger uncertainty/failure, source/evidence
rejections, provider attempt ambiguity, webhook quarantine, reversal and recovery
records are read from the original tables. Benign completed operations do not open
cases. Expected normal provider processing without transport ambiguity is not, by
itself, a new high-severity fraud case. Routine recovery does not create a case by
default, but remains timeline evidence for related cases. Policy schema/version and
fingerprint are recorded; stored classifications are immutable, not recomputed into
new financial authority on each view.

Correlation uses a scoped operation or authoritative scoped invoice identity, and
invoice allocation links. Text similarity, amount and merchant alone never merge
cases. Duplicate observations/origins link once, including across restart.

`record_advisory(auth=..., operation_id=..., context=..., config=...)` accepts the
existing validated controller context only when tenant/principal/operation digest
and contract revision match the actual local operation. It invokes deterministic
controller explanation, not inference. Resulting cases remain ADVISORY_FINDING.
`import_diagnostic` accepts an investigator's bounded legacy snapshot into their
scope, with explicit unverified provenance. It cannot import authoritative banking
facts. Manual `open_case` requires an actual scoped operation; payout sources cannot
be mislabeled as a customer-payment dispute.

## Lifecycle, authority and severity

OPEN → TRIAGED → UNDER_INVESTIGATION → RESOLVED → CLOSED is the main workflow.
AWAITING_VERIFICATION and REOPENED have explicit permitted transitions in
reason_codes_v1.json. Resolution only completes an investigation; it cannot settle
money, approve a payment, reopen an invoice, clear provider review or modify mandates.
Priority is human/local policy review urgency. Severity is explicitly UNASSESSED;
no calibrated fraud/loss or automatically high-severity fraud score is invented.

Actions use expected case versions and request keys. Concurrent stale updates
return conflict; identical retries do not append another action. Assignment requires
an active investigator in the same tenant/principal scope. Notes/findings are
untrusted text with actor and timestamp, never facts for ledger computation.
Action hashes form an append-only application chain. SQLite triggers are not an
immutable storage guarantee against a database/host administrator.

## Timeline and historical cutoff

Timeline entries preserve declared event time, trusted source availability,
collection/persistence time, source key/order and content digest. Mutable projections
(approval state, operation/provider processing views) become available only when
captured, not at original creation. Original signed facts, journal and ledger history
retain their source availability. Provider-reported timestamps remain unverified
annotations and do not control ordering.

Use the first response's `cutoff_at` and `watermark` as `cutoff_sequence` on every
page, with `next_offset`. Equal-time order is deterministic by source kind/order
and observation ID, not claimed cross-source causality. At a historical cutoff the
current case object is omitted; `case_workflow_at_cutoff` is reconstructed from the
selected audit observations. Later notes and later financial transitions are not
included, even when the server fixture clock gives events the same timestamp.
Historical packages use the same frozen observation set and filtered history.

Source collection and exports are bounded. Large evidence sets require narrower
review rather than silently unlimited exports. Timeline gaps identify absent time
provenance, declared times after availability and ordering ambiguity; absence is
not proof an event never occurred. Current case state and financial state remain
separate when no historical cutoff is requested.

## Exposure definitions

Each unique original reservation contributes to one state bucket: RESERVED,
uncertain (DISPATCH_PENDING/DISPATCHED/OUTCOME_UNKNOWN), committed local simulator,
committed offline emulator, definitively failed, released, or unresolved history.
The latest source financial-history sequence at the cutoff determines the bucket.
Currencies are separate maps and exact integer minor units. Outstanding is reserved
plus uncertain plus unresolved; it does not include settled or released attempts.

Attempted, denied-before-dispatch, ever-dispatch-authorized, reconciled and reversal
amounts are non-additive annotations. They overlap base buckets and must not be
summed as loss. Rejected requests without a canonical amount remain explicitly
unknown; a duplicate invoice attempt does not invent another paid/denied amount.
A reversal observation is not a budget credit or proof of restored authority.
Investigator text never participates in exposure calculations.

## Evidence preparation and privacy

`prepare_package` creates a new immutable bundle/version with scoped summary,
structured findings, timeline, exposure, filtered investigation history, requirements
and trust limitations. Profiles differ for supplier payouts, AI-agent security,
mandates and customer-payment disputes. Missing approvals/permits for pre-dispatch
rejections are visible and make a full payout package EVIDENCE_INCOMPLETE, not
fabricated. Customer dispute preparation remains incomplete without actual payment/
dispute evidence; no provider format or universal endpoint is invented.

Complete packages enter READY_FOR_REVIEW. Authenticated confirmation of the exact
digest moves to REVIEWED; local simulated handoff requires the same unchanged case
version/review. New evidence or notes invalidate eligibility under the old review.
RETURNED_FOR_REVISION preserves the old bundle; regeneration creates another version.
SIMULATED_SUBMISSION means LOCAL_INVESTIGATION_HANDOFF_ONLY, never external contest.

Bundles use canonical UTF-8 JSON, no NaN, SHA-256 per artifact plus whole-bundle hash,
fixed safe filenames and a 2 MB size limit. Offline verification detects missing,
changed, extra or unsafe artifact names. Use an independently obtained trusted
package digest to detect an attacker who rehashes an entirely substituted bundle.
Hashes alone prove neither source truth, legal admissibility nor bank settlement.

Secrets, credential fields, account numbers, VPA/email/phone fields and obvious
embedded secret/address/long-number text are redacted. Synthetic destination IDs,
public contract signatures and required opaque operation/actor references remain.
This is a bounded redaction policy, not certified de-identification for arbitrary
free text. Notes must render as text; no command/instruction is executed and no
external AI receives evidence.

## Controlled responses

Case state and reviewed packages have no financial effects. Legacy authenticated
console pause/resume/revoke/accept/contest simulations remain separate; this module
adds no parallel mandate or provider mutation path.

A principal may request `recover_reservation` with explicit boolean confirmation,
exact case version/request key and an operation already evidenced in that case.
It records intent then calls the existing kernel's safe undispatched recovery.
Duplicate response keys do not call the kernel again. A crash between financial
recovery and response recording leaves PENDING for manual financial-event review;
this phase does not blindly retry it or claim a distributed exactly-once action.
Any actual release is decided by the original kernel under its existing lock.

## Authenticated API

Set `app.state.investigation_gateway = fw` through trusted local application setup,
or reuse the existing opt-in loopback local gateway. Development routes are disabled
in production and require loopback and HTTP Basic `tenant/subject` credentials.
Console credentials alone do not create investigator permissions.

Base: `/v1/local/investigations`

| Operation | Route |
|---|---|
| Process scoped events | `POST /sync?limit=100&after_operation_id=...` |
| List/filter/paginate | `GET /cases?state=OPEN&kind=SUPPLIER_PAYOUT&priority=HIGH&limit=50` |
| Manual scoped investigation | `POST /cases` with OpenCaseRequest |
| Case/exposure/findings | `GET /cases/{id}` |
| Historical timeline | `GET /cases/{id}/timeline?cutoff_at=...&cutoff_sequence=...&offset=...` |
| Audit chain | `GET /cases/{id}/history` |
| Note/triage/assignment/priority/finding | `POST /cases/{id}/actions` with ActionRequest |
| Response restrictions | `GET /cases/{id}/response-eligibility` |
| Confirmed kernel recovery | `POST /cases/{id}/reservation-recovery` with RecoveryRequest |
| Create versioned package | `POST /cases/{id}/packages?expected_version=...&request_key=...` |
| Export package | `GET /cases/{id}/packages/{package}` |
| Verify stored package | `GET /cases/{id}/packages/{package}/verify` |
| Review/return/local handoff | `POST /cases/{id}/packages/{package}/actions` with PackageAction |

Typed schemas live in schemas/. State-changing conflicts return 409; scope misses
return 404, unauthorized roles 403 and invalid local identity 401. This is a local
SDK/dashboard-ready API, not production identity certification or a redesigned UI.
