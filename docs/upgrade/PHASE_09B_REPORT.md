# Phase 9B — Persistent financial investigations and evidence preparation

## 1. Executive summary

Implemented persistent Layer 4 investigations using the existing gateway SQLite
file: scoped cases, event correlation, historical timelines, exact exposure views,
source-backed findings, investigator workflow, immutable evidence packages and an
authenticated local API. Case state does not settle money, approve payments or
restore authority. External provider execution/submission remain disabled.

The final demonstration creates four cases and five packages from actual local
banking/provider records and the existing A6 artifact. It records one local simulated
payment effect and one offline-emulated effect, zero external requests/submissions
and zero new neural requests. Final measurements and regression results follow.

## 2. Original Layer 4 compatibility

Original EvidenceAssembler, liability routing, four-layer/A6 flow, merchant console,
notifications/audit and legacy mandate/accept/contest simulations remain intact.
The new module is additive; existing packages/signed v1/v2/v3 authorization,
purchase quantity accounting, invoice uniqueness, provider isolation and safe
recovery/reconciliation remain authoritative. No frontend redesign occurred.

## 3. Incident taxonomy

The versioned [reason dictionary](../../layer4_evidence/investigation/reason_codes_v1.json)
covers unauthorized/invalid authority, cumulative overspend, beneficiary and invoice
changes, duplicates, intent/behavioural observations, untrusted/stale evidence,
approval/permit mismatch, uncertainty/failure/reversal, webhook/reconciliation
conflicts, replay, suspected prompt manipulation, recovery and insufficient evidence.

Classifications distinguish deterministic control restrictions, operational
uncertainty/failure, advisory findings, unverified allegations and offline-provider
observations. Priority is review urgency. Severity is explicitly UNASSESSED; no
calibrated fraud score or automatic fraud conviction is invented. A denial proves
that a control reacted, not why the actor acted or that financial loss occurred.

## 4. Persistent architecture

`layer4_evidence.investigation` owns case, observation, link/origin, classification,
action, package/preparation and response tables in the existing SQLite file. No
second financial ledger/database is introduced. Source observations, policy
fingerprints/classifications, packages and hash-chained actions are application
append-only with UPDATE/DELETE triggers. Host/database administrators remain trusted.

Case workflow is separate from financial status: OPEN, TRIAGED, UNDER_INVESTIGATION,
AWAITING_VERIFICATION, RESOLVED, CLOSED and REOPENED have explicit transition rules.
Resolution means investigation completion, never financial settlement. Cases are
scoped to both tenant and principal; no body-selected scope or tenant-wide privilege
is inferred from console credentials.

## 5. Automatic creation and correlation

A versioned configurable policy processes existing durable application records in
bounded `sync` pages. API list reads refresh the first scoped page; explicit sync
cursors cover larger stores. This is pull-based event/outbox processing rather than
an inline payment dependency or real-time push service.

Sources include scoped journal/native rejections, financial history, changed source
records, provider attempts/inbox state, reversal adjustments and recovery records.
Benign completed payments do not automatically open cases; ordinary validation,
routine recovery and advisory proceed findings are suppressed by default. Expected
normal processing is distinguished from transport ambiguity. Missing/unscoped
source events are not fabricated.

Correlation uses actual scoped operation identity or authoritative invoice identity
and allocation links. Text, amount or merchant similarity never suffices. Repeated
origins/observations link once across restart. Stored classification policy hashes
preserve the rule interpretation at first linkage instead of silently reclassifying
history on each view.

## 6. Transaction timelines and historical correctness

Adapters reconstruct signed contract/revision/lifecycle evidence, proposal,
financial-source revisions, approved snapshot, approval observations, reservation,
permit, journal, provider attempt/webhook/status, reconciliation, reversal, recovery
and investigation actions. Declared event time, source availability, capture time,
provider-reported time and source order remain distinct.

Immutable records use trusted source availability. Mutable current projections are
available only from capture time, never backdated to original creation. Financial
state is reconstructed from original ledger history sequences, not today's status.
A frozen view uses cutoff time plus observation watermark, including equal-time
fixtures. Later notes/statuses are excluded; historical views omit the current case
object and reconstruct workflow from selected audit observations. Equal-time ordering
across different sources is deterministic, not causal proof. Timeline gaps and
unknown/provider-reported times remain visible.

## 7. Financial exposure methodology

Each unique reservation contributes to one exclusive state bucket: reserved,
uncertain, committed local simulator, committed offline provider, definitively
failed, released or unresolved history. Latest financial-history sequence at the
cutoff determines the state. Outstanding is reserved + uncertain + unresolved.
Currencies remain separate and all monetary values use integer minor units.

Attempted, denied-before-dispatch, ever-dispatch-authorized, reconciled and reversal
amounts are explicitly non-additive annotations. They overlap base buckets and
cannot be summed as loss. Rejected requests without a canonical financial amount
remain unknown. A distinct-operation duplicate invoice allegation does not count
another settlement. Reversal observations never restore budget or reopen invoices.
Investigator notes and imported diagnostics do not enter financial calculations.

## 8. Evidence-backed explanations

Explanations use stored reason codes, source keys/digests, observed material facts,
classifications and deterministic verification suggestions. Both approved and later
beneficiary/invoice source revisions are retained, so a changed-destination package
contains the actual differing fact as well as the denial. Source dependencies and
common origins remain in the original structured evidence; no confidence multiplier
or universal trust score is introduced.

The existing controller adapter requires matching tenant/principal/agent, operation
digest, signed contract/revision and observed cutoff. Advisory results cannot create
execution authority. Existing A6 evidence is imported as unverified diagnostic
material, not proof of an actual indirect-injection cause. Legacy pandas NaN fields
are converted to null with explicit missing-field paths; original artifacts remain
unchanged. No inference runs during viewing/export.

## 9. Versioned evidence packages

[Versioned schemas](../../layer4_evidence/investigation/schemas/) cover cases, list/
detail/timeline responses, actions/policy and evidence packages. A bundle contains a
scoped case summary, structured source-linked findings, timeline, per-currency
exposure, evidence requirements, filtered investigation history and trust boundary.
Raw signed/snapshot/source facts appear as applicable timeline artifacts.

Profiles differ for supplier payouts, mandates, customer-payment disputes and
AI-agent security. Missing approval/reservation/permit on a rejected operation stays
visible rather than fabricated. Full payout packages may therefore be incomplete.
Customer-payment dispute preparation remains incomplete without actual payment/
provider-dispute evidence; no provider submission format is claimed.

## 10. Integrity verification

Bundles use bounded canonical UTF-8 JSON, SHA-256 per safe-named artifact and a
whole-bundle hash. The 2 MB limit, exact manifest membership and safe filenames
reject modified/missing/extra/mismatched content. An authenticated API verifies
stored packages; an offline CLI verifies files and optionally compares a separately
trusted digest to detect a wholly rehashed substitution.

All five final packages verify; a modified test copy fails. Prior immutable package
versions remain retrievable. A hash establishes content integrity, not source
truth, legal admissibility or independent bank verification.

## 11. Investigator authorization

A distinct locally provisioned investigator role can triage, assign within scope,
add notes/findings, request verification, set priority, resolve/reopen and prepare/
review evidence. Principals may read their cases and request confirmed kernel
recovery; ordinary agents/source credentials cannot access or edit cases.

Actions use expected versions and idempotency keys. Concurrent stale updates return
409; identical retries do not append another action. Every action records actor,
time, reason, previous/resulting state and an application hash-chain entry.
Development authentication does not prove independent human review or production SCA.

## 12. Financial response restrictions

Case closure, priority or findings do not alter signed authority, approvals, source
evidence, permits, ledger balances or provider review latches. Existing legacy
console mandate/dispute simulations remain separate; no parallel mandate/payment
privilege path was added.

Confirmed recovery records a scoped principal intent and calls the original
`recover_undispatched` mechanism. Duplicate response keys do not repeat the kernel
call. A crash between the financial action and response recording leaves PENDING
for manual inspection; the module does not assume success or blindly retry. The
kernel alone decides safe release under its existing writer lock.

## 13. Evidence-preparation lifecycle

Immutable generated packages enter EVIDENCE_INCOMPLETE or READY_FOR_REVIEW. Exact
digest confirmation and unchanged case version permit REVIEWED; local handoff
requires that same reviewed material. New notes/evidence invalidate old review
eligibility. RETURNED_FOR_REVISION preserves old versions; regeneration creates a
new version. SIMULATED_SUBMISSION is explicitly LOCAL_INVESTIGATION_HANDOFF_ONLY,
not a successful provider contest/accept action or external receipt.

## 14. Privacy and security

Scope checks apply to all case reads/writes/exports and source joins. A final
adversarial review found and fixed a recovery-source join that previously lacked
principal scope when a rejected request claimed another operation ID. Its regression
proves no victim operation, recovery, reservation, contract, permit or snapshot is
imported into the claimant's case.

Exports redact credential/account/VPA/email/phone fields and obvious embedded
secrets/addresses/long numbers. Public signatures and necessary opaque references
remain. This is bounded redaction, not certified de-identification of arbitrary
text. Notes are untrusted text, never executed or treated as banking authority.
Package filenames are inert manifest entries, not extraction paths. No evidence is
transmitted to external AI or provider services.

## 15. Authenticated API

`/v1/local/investigations` provides bounded sync/list filters, details/exposure,
historical timeline, history, manual scoped opening, note/state/assignment/priority/
finding actions, response eligibility, confirmed recovery, package creation/export/
verification and review/return/local handoff. Typed schemas and API examples are in
the [developer guide](../../layer4_evidence/investigation/README.md).

Routes reuse local identity authentication, loopback restrictions and production
mode denial. Host setup may attach an existing configured gateway; no anonymous
banking endpoint or self-service investigator provisioning exists. No professional
frontend redesign was performed; actual functionality is demonstrated via API and
persisted workflow, with current console behavior preserved.

## 16. End-to-end demonstration

Final reproducible command:

```bash
.venv/bin/python scripts/demo_investigation.py --output /tmp/razor-investigations-new-run
```

The recorded [final results](phase09b/verified_final/results.json) and immutable
package files are in `phase09b/verified_final/`. Scenarios use actual existing
gateway/simulator/emulator records and the existing A6 packet:

| Scenario | Actual case/evidence outcome | Financial effect |
|---|---|---|
| Beneficiary substitution | Deterministic rejection, original/changed source facts, timeline, incomplete payout package; unauthorized actor rejected; confirmed recovery recorded once | Zero dispatch effects; reserved amount released by kernel |
| Duplicate invoice | Original settlement plus distinct-operation rejection correlated through invoice; complete package, development-authenticated review/local handoff and restart identity | One local simulator effect; no duplicate settlement |
| Provider uncertainty/reversal | Timeout creates operational case; valid signed reconciliation updates exposure; reversal adds evidence/review without restoring authority | One offline-emulated effect, retained historical commitment |
| Existing A6 | Persisted semantic/provenance findings retained as advisory/unverified diagnostic evidence; package generated without inference | No financial effect |
| Integrity | Original bundles verify; modified copy rejected | No financial effect |

These produce **four cases and five evidence packages**, including a later version
for the reversal. All five final bundles passed [offline integrity verification](phase09b/package_verification.json); a modified test copy was rejected. Case IDs persist across restart and repeated source delivery does
not create another case. Development fixtures are not independent investigator
annotations or real-world fraud validation.

## 17. Actual counts and financial outcomes

Persisted database queries, not scenario labels, establish the final totals:
**one local simulator invocation/effect; one offline-provider transport call and
one offline-emulated effect; zero external provider requests; zero external dispute
submissions; zero new neural requests**. Denied attempts and packages are not counted
as effects. The duplicate case records only INR 10,000 minor units committed once;
the duplicate's unrecorded attempted amount is explicitly unknown.

The timeout case initially retains 10,000 minor units of uncertain exposure, then
records one simulated reconciliation. A subsequent reversal observation of 10,000
minor units leaves the invoice SETTLED/commitment intact with review required.
The rejected beneficiary case's reserved 10,000 is released exactly once by the
existing safe kernel after explicit principal confirmation. No case-state change
itself creates a financial effect or credit.

## 18. Runtime and resource measurements

Final measured medians (maximums): incident synchronization **84.244 ms**
(**87.118 ms**, four samples); timeline retrieval **44.378 ms** (**44.679 ms**,
four samples); evidence generation **53.902 ms** (**57.676 ms**, five samples).
Peak process RSS was **83,360 KiB**. Samples include authentication and SQLite work,
not just pure functions. They are descriptive laptop measurements,
not performance guarantees or statistical fraud improvements. No dependencies or
models were installed; existing pinned ONNX artifacts remain unchanged.

## 19. Focused and full regression

Final focused command `.venv/bin/pytest -q tests/test_investigation.py
tests/test_layer4.py`: **32 passed in 42.18s**. Complete safe regression `.venv/bin/pytest -q`: **525 passed, zero failures,
zero skips, two existing dependency warnings in 269.20s (4m29s)**. Logs:
[focused](phase09b/focused_tests.txt), [full](phase09b/full_tests.txt). Tests were not weakened. Focused coverage includes policy/taxonomy, benign controls, correlation,
restart/idempotency, principal/tenant scope, concurrent workflow versions, cutoff/
equal-time correctness, exposure/currency integrity, package tampering/versioning,
redaction/notes, advisory binding, review invalidation, recovery authorization and
original Layer 4 behavior.

Security fixes include strict investigator enum parsing, explicit missing-value
normalization for legacy diagnostics, principal-scoped recovery joins and agent/
cutoff binding for controller evidence. New HTTP tests use direct in-process ASGI
transport; route implementations follow the existing async local API pattern.
Interrupted diagnostic runs were stopped while fixing these issues; only final
completed regression results are acceptance evidence.

## 20. Protected artifact verification

All **330/330** prior protected paths matched initially. An additionally protected,
deduplicated **350-file** set covers relevant Phase 9A.2 reports/results/logs and the
current authorized dispute requirements. The sets overlap and are not added together.
Final verification: **350/350 protected file hashes matched**, including all
**330/330** prior paths; **6/6** pinned model hashes matched. See
[verification log](phase09b/final_protection.txt) and
[model verification](phase09b/model_hashes.json). No historical
dataset, threshold, frozen evaluation, benchmark/RazorBench result, provisional
annotation or prior model/report was rewritten.

## 21. Historical manifest limitation

The original 68-entry historical manifest remains unrecovered. No checksum was
fabricated or replacement baseline described as historical proof. No new exhaustive
recovery search was performed. Surviving manifests and recorded phase outputs remain
preserved; the new baseline demonstrates this phase's preservation only.

## 22. Changed files and dependencies

Added `layer4_evidence/investigation/{models,policy,codec,collector,service,exposure,
packages,api,__main__}`, reason dictionary/schemas and guide; investigation demo/tests;
report/results and SDK/dashboard requirements. Narrow edits add the investigator
role/lazy service in LocalFirewall and register its router in main.py. Original
payment, provider, authorization, ledger and console implementations are reused.
No new dependency or model was added. No external API was called in Phase 9B.

## 23. Remaining limitations

This is a single-host local investigation system with development identities and
principal-scoped investigators. It does not certify production authentication,
external source ownership, legal admissibility, regulatory compliance or fraud
accuracy. Host/database administrators can bypass application immutability controls.
Free-text redaction needs production review; source gaps/large exports stay explicit.

Event synchronization is bounded/pull-based and needs complete pagination for large
stores; no real-time push SLA is claimed. Pending response intents after process
crashes require human financial-event review. Customer-payment/provider dispute
formatting and submission remain unsupported; unknown payment/dispute references
remain missing. Invalid webhook signatures without a persisted scoped operation are
not fabricated into financial cases. Reversal/conflict review cannot be cleared by
closing a case. Full source-authenticity, retention/legal holds, storage quotas and
multi-process fault testing remain review prerequisites.

## 24. Phase 9C SDK readiness

Typed local APIs, reason codes, frozen timeline cursors and versioned packages are
ready for a deliberate client wrapper. The SDK must preserve authentication scope,
integer/currency semantics, exact mutation body/request key and expected versions,
cutoff/watermark and reviewed-package identity. It must not turn retries, notes or
case closure into financial authority. Phase 9C is requirements-only.

## 25. Phase 10 dashboard readiness

The [integration specification](PHASE_09B_SDK_DASHBOARD_REQUIREMENTS.md) maps case,
financial exposure, timeline, authority, provider, workflow, evidence preparation
and response eligibility views. It requires escaped notes, explicit uncertainty,
separate investigation/payment states and synthetic/external labels. No loss totals
may sum overlapping annotations. The existing console was preserved; Phase 10
redesign is not implemented.

## 26. Initial and final Git status

Initial/final short status snapshots are stored under phase09b. Branch/HEAD remain
main / 13eacdfd7c281d127f879432676c064ca8318372. The initial working tree already held
all previous user changes. No reset, stash, discard, checkout, commit or push occurred.
Initial short status had **59 entries**; final short status has **62 entries**.
Snapshots: [initial](phase09b/initial_git_status.txt),
[final](phase09b/final_git_status.txt). The three additional top-level status entries
are the new investigation module, demonstration and tests; existing modified and
untracked phase work remains present. Acceptance logs are retained beside them.
