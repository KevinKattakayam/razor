# Phase 9C SDK and Phase 10 dashboard integration requirements

Requirements only. Neither an SDK release nor a dashboard redesign is implemented
in Phase 9B. Existing merchant console and simulated actions remain available.

## Phase 9C client contract

Use the authenticated `/v1/local/investigations` API and versioned schemas under
`layer4_evidence/investigation/schemas/`. Production identity/authorization needs a
separate design; local Basic credentials, loopback restrictions and tenant/principal
identity records are development boundaries. Never accept a tenant parameter as a
substitute for authenticated scope. Agents must not acquire investigator privileges.

- Provide typed list/detail/timeline/exposure/history and evidence-package methods.
  Preserve exact integer minor units and currency maps; absent evidence is not zero.
- Support case-kind/state/priority filters, case pagination and bounded sync cursors.
  Large stores need explicit successive sync pages; first-page list refresh is not
  a full unbounded backfill or push notification system.
- Capture both timeline cutoff time and observation watermark; echo both for every
  page and historical export. Equal-time cross-source order is deterministic, not
  causal proof. Display current workflow separately from historical financial views.
- Cache stable observation/package digests with scope, case version, cutoff and
  watermark. Never reuse another tenant's cached case or silently show newer data
  under an old as-of timestamp.
- Mutations require the exact expected case version, stable request key and complete
  original request body on retry. A 409 means refetch/review; do not blindly mutate
  a new version or regenerate an idempotency key for an uncertain response.
- Typed responses must retain classification, explicit UNASSESSED severity, review
  priority, missing evidence and trust limitations; no universal fraud probability.
- Wrap package creation/export/verification/review/return/local handoff as separate
  actions. Bind review confirmation to the exact stored digest and unchanged case
  version. Old package versions remain retrievable and cannot be silently replaced.
- Keep reservation recovery a separately confirmed principal action invoking the
  existing kernel. Case resolution must never become financial settlement, signed
  authority, permit issuance, provider dispatch or reversal-credit approval.
- Treat pending case response records as uncertain workflow outcomes after crashes;
  inspect original kernel recovery history before any further human action.
- Expose no external submission/payment/mandate API. Customer disputes, payout
  investigations/reversals, refunds and TPAP issues need distinct future transports.

Independent review is required for strong identity, secret handling, production
shared storage/isolation, retention/legal holds, multi-process crash tests, rate and
storage quotas, evidence-source authenticity and any new privileged response API.

## Phase 10 dashboard data and workflow

| View | Data/API | Interpretation |
|---|---|---|
| Investigation list | Case ID, kind, category, classification, workflow, priority, UNASSESSED severity, assignee/version | Investigation state, not payment approval or a fraud conviction. |
| Financial detail | Per-currency exclusive reservation buckets and non-additive annotations | Never add attempted/denied/reversed/reconciled values as financial loss. |
| Evidence timeline | Source key/digest, source order, availability, capture, declared/provider time, trust and gaps | Show unknown times and equal-time ambiguity; freeze time plus watermark. |
| Financial authority | Signed contract, revision, objective, source snapshot, approval/reservation/permit references | Investigator notes and model observations cannot replace authoritative facts. |
| Provider/reconciliation | Offline environment, request/key references, attempt/inbox/status/reversal evidence | Clearly label local emulator versus actual external verification. |
| Investigation workflow | Triage, assignment, notes, verification requests, findings, resolution/reopen | Case closure is independent from settlement and review latches. |
| Evidence preparation | Missing requirements, immutable versions/digests, review and local handoff | No external contest receipt or legal-admissibility badge. |
| Response eligibility | Actor role, confirmation, scoped operation, kernel recheck requirement | No generic “approve payment” or “restore authority” case button. |

Render all notes/document/model text as escaped text. Do not execute or trust embedded
instructions, infer prompt-injection causation from fixtures, or expose raw account/
credential data. Package downloads are bounded canonical JSON bundles; safe filenames
are manifest entries, not arbitrary extraction paths.

A professional dashboard may later visualize timelines and exclusive exposure
buckets with source-linked drilldown. Avoid presenting incomplete evidence as a
confirmed loss or reversal as restored budget. Customer-payment dispute format/
submission, tenant-wide investigator access and production case retention remain
explicit prerequisites; the current API scopes investigators to one principal.
