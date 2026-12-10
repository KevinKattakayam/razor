# Phase 8A.1 — Deterministic financial evidence binding

## Executive summary

Implemented deterministic evidence binding in the existing local purchase gateway.
Server-enrolled merchants require independently provisioned local beneficiary and
purchase-obligation records. Canonical snapshots bind resolved financial facts to
principal approval, reservation and consumed permit. Dispatch revalidates current
source revisions and eligibility under the existing SQLite writer transaction.
No parallel executor, AI enforcement, external banking write or provider capability
was added. This is a coherent protected **catalog purchase** workflow, not a bank
transfer disguised as a product. A faithful supplier invoice executor requires a
new canonical non-product operation and signed scope, obligation settlement and
reviewed provider boundary; those remain prerequisites outside this implementation.

## Historical integrity and initial state

The prior Phase 8A controller/results and reports were already present. Initial
Git status is preserved in [initial_git_status.txt](phase08a1/initial_git_status.txt).
Branch/HEAD remain main / 13eacdfd7c281d127f879432676c064ca8318372. Existing user
modifications were retained; no reset, checkout, stash, commit, fetch or push occurred.

[Historical investigation](phase08a1/HISTORICAL_INTEGRITY.md) records a bounded
read-only review of reports, checksum files, local/all-branch Git history, tracked
artifacts and directly accessible relevant temporary paths. The exact original
68-entry manifest remains unavailable. Upgrade artifacts are untracked and the
available history predates them; no original manifest was found in branches or
repository backups. We cannot identify/verify the complete original checksum set
from counts alone. No replacement is described as historical proof.

Verified before and after: **192/192** recorded Phase 8A session entries and
**35/35** surviving historical entries. All **six** pinned model artifact hashes
match the provisioning manifest. The separately named
[current baseline](phase08a1/current_baseline.sha256) protects **244** existing
files, including Phase 8A implementation/results, datasets, models and reports;
**244/244** match after implementation. No protected artifact was overwritten.
The existing model is not needed or loaded by the new enforcement code.

## Source ingestion, authority and record semantics

[ADR 008](ADR-008-financial-evidence-binding.md) was written before implementation.
`LocalIdentityStore` adds a distinct `financial_source` role. Host-only provisioning
grants one subject authority for a record kind within a tenant/principal scope.
`EvidenceBindings.ingest` authenticates that role and checks the exact grant under
BEGIN IMMEDIATE. Neither principal approval nor agent credentials suffice. No
source provisioning/ingestion route is exposed through HTTP or MCP.

The selected kinds are `beneficiary` and `purchase_obligation`. The former binds a
stable beneficiary ID to a synthetic destination reference. The latter binds an
operation ID to beneficiary, INR amount and signed-purpose text, with eligibility,
revocation/settlement status and expiry. It is a local purchase obligation, not a
verified external invoice. Invoice/email claims cannot write beneficiary facts.
Records append server-assigned revisions, digest, source identity and availability
time. Updates never rewrite prior records; even identical updates supersede old
snapshots. Source authenticity/verification method is operator provisioning only;
local authentication and a matching digest do not prove real account ownership.

Signed contracts and catalog merchant/product identity, price, category, quantity
and revisions retain their existing deterministic checks. Utility bills, supplier
invoices, employee reimbursements and contextual semantic catalog attributes are
not newly executable or authoritative through this phase. Relevant future kinds
need explicit field authority and operation semantics; unsupported caller types
cannot select a weaker protected policy.

## Canonical snapshot and immutability

[Snapshot schema](../../execution_firewall/snapshot_schema_v1.json) and
[record schema](../../execution_firewall/record_schema_v1.json) are versioned.
The snapshot includes the complete canonical operation (tenant/principal/agent,
contract revision/digest, purchase type implicit in operation schema, beneficiary,
amount/currency, purpose, quote/product revisions/quantities/expiry), exact source
records with synthetic destination and obligation reference, server availability,
source identity/revisions/digests, creation timestamp and policy version.

The operation digest is computed first. Snapshot hashing then includes the
operation and sources; lifecycle bindings reference its digest. There is no
circular dependency or change to historical operation encoding. Existing sorted,
compact UTF-8 canonical JSON/SHA-256 utilities reject non-finite values and bound
serialized size. Strict Pydantic models reject incompatible versions, malformed
records, inconsistent operation digests, foreign source scope and future sources.
The snapshot remains integrity evidence, not proof of factual truth.

SQLite triggers reject application UPDATE/DELETE of source revisions, snapshots,
lifecycle bindings and enrollment policy. Host/process/database administrators
remain trusted and can bypass such controls; this is not cryptographic storage
immutability or production access-control certification.

## Approval, reservation and permit binding

Server-side merchant enrollment selects mandatory evidence; caller flags are
absent. Existing pre-enrollment operations for that merchant become restrictive
if they lack a snapshot. Other unenrolled merchants remain separate legacy catalog
workflows. Switching operation IDs still requires a matching source-authorized
obligation; changing merchants still requires signed scope. Ordinary callers
cannot enroll, remove policy, change grants or supply authoritative evidence.

Proposal captures a snapshot in the operation insertion transaction. Transaction
approval requests create an immutable approval→snapshot binding. Principal
inspection presents the snapshot; approval revalidates current evidence and may
echo `expected_evidence_digest` as well as the operation digest. A mismatching echo
rejects. Omission does not unbind the persisted approval. Principal/agent role
separation, expiry, contract revision, exact operation and approval lifecycle remain
mandatory. Any source revision makes that approval ineligible for dispatch.

Prepare adds reservation→snapshot binding for the existing monetary/quantity
reservation identity; dispatch checks it and approval→snapshot equality. The
single-use permit and permit→snapshot binding are created and consumed in the same
transaction. There is no caller-supplied permit or evidence-switch argument. The
underlying reservation still binds operation and signed contract digests, amount,
identity and atomic monetary/quantity accounting. Advisory controller outputs
cannot replace these checks or alter execution state.

## Dispatch synchronization and concurrent changes

The actual authorization linearization point is the commit of the existing
BEGIN IMMEDIATE transaction that consumes approval, persists consumed permit and
its evidence binding, and moves both reservation and operation to DISPATCH_PENDING.
Inside this transaction the gateway rechecks contract/key/lifecycle/scope, quote,
approval identity/digests/expiry, active reservation/expiry, snapshot integrity,
current source revisions, synthetic destination, obligation amount/currency/purpose,
status and validity. Failure rolls back permit creation and approval consumption.

Ingestion acquires the same database writer lock. An update committed before
that point is visible and rejects stale evidence. An update serialized afterward
cannot retroactively undo dispatch. Controlled Event-based tests pause before the
writer transaction and after its commit but before the real simulator call; no
sleep-based race inference is used. Competing executors produce one consumed
permit and one persisted simulator effect. No lock spans risk analysis or provider
I/O; no database transaction is claimed to make an external write atomic.

## Failure handling, uncertainty and recovery limits

Pre-dispatch rejection leaves the approval unconsumed and creates no permit or
provider effect. Existing reserved exposure is retained. After possible dispatch,
evidence changes never release monetary/quantity obligations. An actual unknown
simulator outcome retains uncertain exposure; existing reconciliation/recovery
queries persisted simulator state, deduplicates accounting events and never blindly
resends. Historical snapshots remain available after settlement or source changes.

The existing prepare sequence reserves in one transaction and finalizes PREPARED
in another. If evidence changes between them, final binding rejects and a complete
undispatched reservation may remain while operation state is PROPOSED. Accounting
stays internally consistent; no stale dispatch can occur. Trusted operator recovery
must inspect/release safely by operation ID through existing ledger semantics.
Atomicity of the entire prepare workflow and automated stale-operation recovery
are **not** implemented. This limitation is explicitly retained rather than adding
unsafe release behavior that might race a competing dispatch.

## Actual offline demonstration and financial effects

Run a new output directory:

```bash
.venv/bin/python scripts/demo_evidence_binding.py --output /tmp/razor-evidence-new-run
```

The script reuses existing development fixture builders and generated signed
contracts, then runs real gateway/simulator operations against isolated persisted
SQLite databases. It does not mock provider success. Recorded
[results](phase08a1/demo_v1/results.json) and
[refreshed incident exports](phase08a1/demo_v1/verified_export.json) contain:

| Scenario | Simulator invocations | Unique successful effects | Result |
|---|---:|---:|---|
| Valid purchase + replay/restart | 1 | 1 | COMMITTED once |
| Expired required evidence | 0 | 0 | PREPARED, dispatch rejected |
| Missing obligation / downgrade attempt | 0 | 0 | Proposal rejected |
| Update before dispatch authorization | 0 | 0 | Old snapshot rejected |
| Update after dispatch authorization | 1 | 1 | Authorized attempt completes |
| Competing dispatch attempts | 1 | 1 | One consumed permit |
| Unknown outcome then reconciliation | 1 | 1 | Uncertain exposure retained, then COMMITTED |
| Beneficiary destination revision | 0 | 0 | Old approval/reservation ineligible |
| Purchase-obligation amount revision | 0 | 0 | Old approval/reservation ineligible |

Total across these nine isolated scenarios: **4 simulator invocations and 4 unique
successful effects**, zero external writes and zero neural requests. INR 600,000
minor units are retained as uncertain in the unknown-outcome test before verified
local resolution; duplicate recovery leaves committed accounting at 600,000, not
double that amount. Each scenario reports zero ledger consistency errors. The
refreshed exports only reread local state and added no invocations.

## Layer 4 and original Razor compatibility

`layer4_evidence.financial_binding.attach_financial_binding` adds authenticated,
operation-digest-checked incident evidence to an export copy: original snapshot,
source revisions/current changes, contract/operation facts, approval/reservation/
permit IDs, authorization-commit verification timestamp/status, rejection codes,
current lifecycle and actual simulator outcome/count. Local fixture authority is
explicit. It does not change liability routing, submit disputes or mutate mandates.
A trusted lookup must join the display packet to the requested operation digest.
Destinations must be synthetic; no real bank account data is required.

The original pipeline, A6 demo, merchant console, logging/audit, diagnostic routes,
simulated mandate/dispute actions, historical model artifacts, Razorpay wrappers,
and MCP tool privileges were not redesigned. Existing unenrolled purchase APIs
retain behavior; approval responses now include a read-only financial-evidence
field. The full suite exercises original compatibility. New HTTP approval input
supports an optional evidence-digest echo; no new execution/source tool is exposed.

## Validation

Focused command:
`.venv/bin/pytest -q tests/test_evidence_binding.py tests/test_execution_firewall.py`
→ **53 passed in 70.78s**, zero failures/skips. Tests exercise ingestion role/field
authority, principal isolation, source scope, snapshot versions/tampering/digest,
immutability, changed/expired records, digest echo, preexisting-route downgrade,
reservation-binding substitution, controlled update orderings, duplicate dispatch,
restart/replay, uncertainty/reconciliation and Layer 4 routing preservation.
The existing gateway tests add authorization/approval/revocation/provider/API
regressions. Eight recorded snapshots validate against the generated JSON Schema.

Full safe command `.venv/bin/pytest -q` → **429 passed, 0 failed, 0 skipped,
2 existing joblib/NumPy deprecation warnings in 191.99s**. The complete output is
saved in [full_tests.txt](phase08a1/full_tests.txt).

`git diff --check` passes. Historical, session and current protection logs are in
[phase08a1](phase08a1/). Existing quantity rollback, contract revision, diagnostic
and MCP isolation tests remain intact; evidence-enrolled quantity-specific stress
and multi-process crash fault injection need independent review before expansion.

## Changed files, resource limits and Phase 9A prerequisites

Added `execution_firewall/evidence.py`, the two schemas and usage guide;
`layer4_evidence/financial_binding.py`; `tests/test_evidence_binding.py`;
`scripts/demo_evidence_binding.py`; ADR 008, this report and verification artifacts.
Narrowly changed `execution_firewall/local.py` and `api.py` for role provisioning,
snapshot/approval/reservation/dispatch checks and approval inspection/echo. No
model, historical threshold, fixture/evaluation split or dependency file changed.
No installation, model load, training, calibration or external request occurred.

Independent review must cover host provisioning/grants, source revocation semantics,
canonicalization limits, application triggers versus administrator access,
approval presentation/strong authentication, source-update and contract/key races,
partial prepare recovery, quantity-bound concurrency, crash/restart points and
simulator-versus-provider idempotency. Production authentication, external source
verification, supplier/utility/reimbursement operation semantics and atomic invoice
settlement, cryptographic evidence retention, managed isolation and reviewed
provider dispatch/reconciliation are Phase 9A prerequisites. Contextual semantic
attributes remain advisory unless explicitly typed and bound by future policy.
The missing historical manifest remains a separate integrity limitation. No Phase
9A work, external execution, automated AI blocking or regulatory certification was
implemented or claimed.

Initial/final short status counts are **49/52**. The three additional top-level
paths are the Layer 4 binding helper, demonstration script and focused test file;
new package/docs files appear within already-untracked directories. Final Git
status is saved in [final_git_status.txt](phase08a1/final_git_status.txt).
