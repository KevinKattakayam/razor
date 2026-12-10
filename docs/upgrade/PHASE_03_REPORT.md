# Razor Phase 3 report

## 1. Executive summary

Phase 3 adds a single-host SQLite financial exposure ledger for **local simulation only**. It atomically allocates integer INR paise against signed contract authority, preserves obligations across revisions, persists operation idempotency, models uncertain simulated dispatch, deduplicates simulated reconciliation events and checks cached account totals against reservation rows. It does not execute or prevent external payments. Every ledger and diagnostic response continues to deny financial execution.

## 2. Source state and protection

Initial commit: `13eacdfd7c281d127f879432676c064ca8318372`, branch `main`, two commits ahead of `origin/main`. The initial working tree contained uncommitted Phase 1/2 files and the two earlier user-modified files `results/a6_evidence_packet.json` and `results/console_demo_state.json`. They were preserved. Before work, `sha256sum results/* simulator/data/* > /tmp/razor-p3-before.sha256` recorded 15 artifacts. No model, dataset, frozen split, threshold or historical result was altered. No provider API operation, model download or retraining occurred. The prior reports and source confirmed 169 Phase 2 tests, execution denial, local Ed25519 contracts and disabled write routes.

## 3. Reuse and trust boundary

The ledger reuses `AuthorizationRegistry`, `IntentContract`, `ProposedAction`, Pydantic strict minor-unit validation, cryptographic verification, lifecycle state and the Phase 1 diagnostic execution denial. The ledger shares **the same SQLite file** as the authorization registry; a separate ledger file would leave a revocation/reservation race. Issuer registration and lifecycle changes remain trusted local Python methods. Ledger mutators are likewise internal offline simulation methods and are not exposed through HTTP. Ordinary evaluation requests never allocate authority. Caller-supplied transaction facts remain unverified, even when matching a signed contract. Neither signature verification nor reservation gives payment execution permission.

## 4. Accounting model and database guarantee

`financial_ledger/ledger.py` creates `budget_accounts`, `financial_reservations`, `financial_events` and `financial_history` in the existing authorization database. Accounts are unique by tenant and stable signed contract ID; principal and INR currency cannot change within a funded family. The account stores signed ceiling, current revision, gross committed consumption, reserved exposure, uncertain exposure and a version. Available authority is `max(0, ceiling − committed − reserved − uncertain)`. `over_ceiling` reports deficits after a signed ceiling reduction. Reserved and uncertain are disjoint buckets. Complete simulated success moves uncertain to committed; definitive failure, pre-dispatch release, cancellation or expiry frees an obligation. Gross committed consumption is never reduced by a refund. No FX or floating point accounting is performed.

SQLite `BEGIN IMMEDIATE` serializes writers on the same local database file across independent connections and processes. Reservation verifies signed authorization, current head revision and account totals after acquiring the write transaction, then changes account and reservation in one commit. The test injected an insert failure after the account update and confirmed rollback. The account checker recomputes totals from reservation states; a discrepancy blocks new allocation. No lock spans ML inference or provider calls. Supported boundary: one host with a local SQLite filesystem; distributed, network filesystem and disaster-recovery behavior are unverified.

## 5. Contract revision and budget continuity

`AuthorizationRegistry.register` now updates an existing budget ceiling/revision in the **same writer transaction** as registration and appends a financial history row. It rejects changed principal or currency for an existing family. Committed, reserved and uncertain totals are untouched. Old revisions are superseded and cannot reserve. A lower signed ceiling may leave obligations above authority; it grants no further allocation. A higher signed revision can increase authority. Revocation, suspension, expiry or key invalidity prevents new reservations but does not erase obligations. There is no ordinary replenishment method or automatic rollover.

## 6. Atomic reservation and idempotency

`reserve` requires a strict `ProposedAction`, an operation ID and a bounded TTL. It recomputes the exact canonical transaction SHA-256 digest from the action, and computes an operation digest covering tenant, principal, agent, contract family/revision, action, transaction digest, amount and currency. `(tenant, operation_id)` is unique. Exact retry returns the original reservation with `idempotent_retry=True`, `current_authorization_verified=False` and execution denied; it cannot renew expired or revoked authority. Modified content using the same ID fails. The reservation stores tenant, principal, agent, account, revision, amount, currency, transaction digest, expiry and contract digest. It is marked `local_simulation`; no API flag can promote it to an executable permit. Every allocation verifies signed scope and the current revision inside the writer transaction. Insufficient authority returns `insufficient_authority` and changes no balance.

## 7. Lifecycle transition matrix

| From | Allowed next state | Accounting effect |
|---|---|---|
| `RESERVED` | `RELEASED`, `CANCELLED`, `EXPIRED` | Remove reserved exposure; expiry requires server time past deadline. |
| `RESERVED` | `DISPATCH_PENDING` | Move reserved to uncertain immediately. Local simulation only. |
| `DISPATCH_PENDING` | `DISPATCHED`, `OUTCOME_UNKNOWN` | Retain uncertain exposure; `DISPATCHED` requires unique stable simulated provider reference. |
| `DISPATCHED` | `OUTCOME_UNKNOWN` | Retain uncertain exposure. |
| `DISPATCHED`, `OUTCOME_UNKNOWN` | `COMMITTED` via matching simulated success event | Move uncertain to gross committed. |
| `DISPATCHED`, `OUTCOME_UNKNOWN` | `FAILED` via matching definitive simulated failure event | Free uncertain exposure. |
| `COMMITTED`, `RELEASED`, `FAILED`, `EXPIRED`, `CANCELLED` | none | Terminal; same-state retry is idempotent, conflicting transition fails. |

Unknown simulated outcomes retain uncertainty. A `DISPATCH_PENDING` crash is deliberately conservative: exposure remains allocated, even when the operation may not have reached a provider. Recovery requires future independently verified reconciliation or an operator procedure; no timeout or automatic retry can free or resend it. Concurrent release and dispatch serialize under the same writer lock. The ledger has no external write dispatcher.

## 8. Reconciliation, replay and refunds

`reconcile_simulated` accepts only an explicitly local simulation event with a unique tenant-scoped event ID, provider reference, exact transaction digest, integer amount and currency. The event must match a dispatched reservation. Exact event replay returns the existing state without duplicate effects. Reused event IDs with different content, mismatched facts, out-of-order success and conflicting terminal outcomes fail. A provider reference is unique per tenant. This is **not** a verified external provider event. No inbound webhook is connected to the ledger. Partial capture, partial refund, full refund and provider event assertion from ordinary callers are unsupported; a refund cannot silently restore delegated authority. A future adapter must verify provider authenticity and reconcile actual settlement/return facts before any financial transition.

## 9. Pipeline, API and evidence compatibility

The existing evaluation API and Phase 1/2 behavior remain diagnostic. `pipeline.py` now attaches a `financial` evidence object stating `not_invoked_diagnostic`, no account or reservation, no execution permission and the reason. It makes no ledger mutation. Ledger account and reservation read models expose ceiling, committed, reserved, uncertain, outstanding, available, state, operation/transaction references, local simulation classification and `execution_authorized=False`. Financial history stores operation digests and timestamps, rather than raw sensitive payloads. These records are not cryptographically immutable. The console conditionally displays diagnostic financial status, absence of a reservation and execution denial when a packet includes that evidence. It has no ledger management workflow. Existing provider financial write endpoints remain HTTP 403. No public ledger or reconciliation endpoint was added.

## 10. Offline demonstration

Command: `PYTHONDONTWRITEBYTECODE=1 PYTHON_DOTENV_DISABLED=1 .venv/bin/python scripts/demo_financial_ledger.py` (exit 0). An ephemeral Ed25519 key, INR 10,000 cumulative ceiling and INR 6,000 per-transaction ceiling were used in temporary SQLite storage. Two simultaneous INR 6,000 requests produced **one reservation and one insufficient-authority denial**. An identical retry returned the same reservation; modified content with the same operation ID was rejected. Releasing the unused reservation restored INR 10,000 available. Another INR 6,000 reservation moved to uncertain exposure on local simulated dispatch and stayed allocated. A matching simulated success moved INR 6,000 to committed. Replaying the event had no second effect. Reopened storage retained the account and idempotency. Revocation rejected a new reservation. Consistency errors: zero. Financial execution permission: false. Provider operations: zero.

## 11. Tests and artifact integrity

Phase 2 baseline documented **169 passed, 0 failed, 0 skipped**, with two existing NumPy/joblib deprecation warnings. Phase 3 first focused run: 20 tests, 2 failed due to incorrect test expectations (a revised ceiling below the contract's per-transaction limit, and a pre-dispatch event rejected first for a provider-reference mismatch). Assertions were corrected without weakening the security behavior. Subsequent focused run: 20 passed. After additional accounting and concurrency coverage, final focused command `PYTHONDONTWRITEBYTECODE=1 PYTHON_DOTENV_DISABLED=1 .venv/bin/python -m pytest tests/test_financial_ledger.py -q -p no:cacheprovider` passed **28 tests, 0 failures, 0 skips** in 1.64 seconds. It covers strict amounts, scope, exact-budget boundary, thread and separate-process contention, identical operation races, release/dispatch and revocation/reservation races, revision continuity, expiry, uncertainty, simulated reconciliation, duplicate/mismatched events, provider-reference collision, rollback and corruption detection. The final complete safe suite command `PYTHONDONTWRITEBYTECODE=1 PYTHON_DOTENV_DISABLED=1 .venv/bin/python -m pytest tests -q -p no:cacheprovider` passed **197 tests, 0 failures, 0 skips** in 4.94 seconds with the same two existing dependency warnings. `node --check console/app.js` exited 0. No external provider operations occur in these tests.

`sha256sum -c /tmp/razor-p3-before.sha256` reports **15/15 OK**, including the two user-modified result JSON files. `git diff --check` exits 0. The hash manifest is stored only in `/tmp`; the protected files remain unchanged.

## 12. Files changed

- Added `financial_ledger/__init__.py` and `financial_ledger/ledger.py`: SQLite accounts, atomic reservations, lifecycle, idempotency, simulated reconciliation, financial history and consistency checks.
- Updated `authorization/registry.py`: same-transaction contract revision and budget-ceiling continuity with family identity check.
- Updated `pipeline.py`: explicit diagnostic financial evidence and execution denial.
- Updated `console/app.js`: conditional financial status display without implying a payment hold or provider outcome.
- Added `tests/test_financial_ledger.py` and `scripts/demo_financial_ledger.py`: focused security/concurrency tests and the provider-free offline demonstration.
- Added this report and `ADR-003-local-financial-ledger.md`.

## 13. Remaining threats and Phase 4 prerequisites

The local Python service methods do not establish production caller identity or privilege separation. Proposed merchant, beneficiary, cart and amount facts are still caller supplied. A local reservation is not a bank/provider hold. Reconciliation events are trusted fixtures only; webhooks are not verified or connected. There is no durable outbox or actual provider request, no independent user approval, no exact transaction-bound customer step-up, no account backup/recovery validation, no operational resolution for indefinitely uncertain outcomes and no cryptographically immutable financial log. A compromised process or database can alter local state. Aggregate/accounting performance at high volume is unmeasured. Local SQLite writer serialization does not imply multi-host safety.

Before any execution can be enabled, an independent review must validate the authenticated principal and agent boundary, issuer and signer custody, authoritative transaction construction, tenant isolation, account/revision locking semantics, operation and provider idempotency, signed approval binding, verified provider webhook provenance, reconciliation/crash recovery, backup restore and refund policy. Phase 4 should design a controlled execution boundary and provider sandbox adapter only after those controls are specified and tested. This report does not authorize Phase 4 work or claim external payment prevention.

## 14. Final validation and Git status

The final demo command printed `concurrent_6000_successes=1`, `concurrent_6000_denials=1`, `uncertain_exposure_retained_minor=600000`, `reconciled_committed_minor=600000`, `replayed_event_no_double_count=True`, `restart_persistence=True`, `revocation_blocks_new_reservation=True`, `consistency_errors=0`, `execution_authorized=False` and `provider_operations=0`. `sha256sum -c /tmp/razor-p3-before.sha256` reported 15/15 `OK`; `git diff --check` exited 0. The final branch remains `main...origin/main [ahead 2]` at the initial commit. Tracked changes from prior phases remain in `console/`, Layer 3, Layer 4, `main.py`, `pipeline.py`, `requirements.txt`, demo scripts and the two user-modified result JSON files. Untracked directories include prior `authorization/`, `docs/upgrade/`, `docs/upgrade_audit/`, prior tests/scripts and new `financial_ledger/`, `scripts/demo_financial_ledger.py`, `tests/test_financial_ledger.py`. No commit or push was made.
