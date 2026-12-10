# Phase 10B — interactive local financial workflows

## Executive summary and acceptance

Razor's lightweight operations workspace now drives the existing loopback financial API through distinct agent, principal and investigator identities. A real headless Chrome run completed contract approval, native supplier invoice proposal, transaction approval, reservation, local simulated execution, investigator case creation and evidence package generation. The isolated database recorded **one committed operation and one successful local effect**, with **zero external provider requests** and **zero browser exceptions or failed network loads** in that run. This is a working local simulator flow, not production banking. Full product acceptance remains conditional on the gaps below.

## Phase 10A baseline and Phase 9C prerequisite

Phase 10A's reported 564 passes and read-only browser state were confirmed from its report. Phase 9C's final report is absent; its SDK, MCP adapter, API surface and test coverage exist. No Phase 9C result is inferred from the missing report. Initial branch was `main` with a large pre-existing dirty tree; no reset, stash or commit was performed. The original A6 console remains `/index.html` and the new workspace remains `/razor.html` (root redirects there).

## Audit SQLite mismatch and artifact classes

The Phase 9C baseline lists `results/evidence_audit.sqlite` with SHA-256 `c646cb6cf2118ef4e3af71a8c561dec57a2709ff2880575a68c7e26cebbbb8d8`; the current file is `e16601321eccba44ffa62948481ed894f9705fbad0e43ccdb07ff19aa9403bb7`. It is an ignored local runtime SQLite store, not a frozen model or evaluation split. Read-only SQLite `PRAGMA integrity_check` returned `ok`; there are 10 ledger rows for `demo-merchant`, from 2026-08-25 through 2026-09-06. The unkeyed SHA-256 chain validates using the current code; no `AUDIT_HMAC_SECRET` was loaded in that verification process. The file modification time is 2026-12-10, later than its last ledger row. This does **not** explain the byte difference. The original database was not rewritten, vacuumed or repaired. A forensic comparison against an original byte copy would be needed to establish the cause. The original 68-entry historical manifest remains unresolved.

The unmodified Phase 9C manifest remains in `docs/upgrade/phase09c/protected_before.sha256`. `docs/upgrade/phase10b/immutable_from_phase09c.sha256` is a derived 428-path research-artifact check that excludes only the mutable runtime audit DB; **all 428 matched**. Future integrity checks should verify the database's logical chain and backup separately from immutable research checksums. An unkeyed local chain offers integrity detection within this store, not independent proof of authenticity.

## Browser identity and financial workflow

The console retains its existing development HTTP Basic guard. The operator separately enters a scoped local agent, principal or investigator identity; the secret stays in tab memory and is cleared on identity switch. Browser controls only call `/v1/local/*`; the server independently checks loopback, role, tenant, principal, signed authority, operation digest, evidence digest, expiry and lifecycle. A separate operator reconciliation role and trusted-source administrator remain host-only because no safe browser APIs for them exist. No universal browser credential or external-provider selector was added. The developer Basic mechanism and browser-managed cache are **not** production authentication or CSRF architecture.

An agent can request signed contract approval, select an eligible synthetic invoice and matching signed authority from a scoped read-only endpoint, propose a native supplier invoice or catalog purchase by stable operation ID, request transaction approval, inspect authoritative facts, prepare a reservation and execute local simulation. The server resolves amount, beneficiary and destination; browser input cannot supply them. The new `/v1/local/agent/proposal-options` endpoint reads only the authenticated agent's principal scope, verifies active signed contracts and source records, excludes allocated invoices, and is bounded to 100 contracts/invoices; the financial kernel rechecks at submission and dispatch. The principal queue retrieves the exact contract/operation and financial evidence, then sends expected digest and evidence digest with an explicit approve or reject decision. Buttons are disabled during requests; after a write, the screen reloads authoritative state. A transport failure is reported as an unknown outcome requiring status inspection, not an automatic retry. Repeated execution retains the existing server idempotency and single-use permit behavior.

The operation page now summarizes actual state, amount and approval above its full JSON trail. The overview counts only committed local operations in monetary volume, grouped by currency; it never calls denied attempts money saved. The first 50 scoped records are shown, so the counts are page-scoped. Native invoice assessment is explicitly descriptive and does not present an ML fraud probability.

## Investigation, evidence, recovery and risk

An investigator can synchronize observations, open a scoped case, inspect its timeline and chain history, record a version-bound note/finding/state transition, prepare a versioned package, verify its stored digest, review or return it, and mark a **local simulated** handoff. Existing server state transitions and evidence requirements remain authoritative; package versions are preserved. A principal can inspect cases and request recovery only for a linked operation, with confirmation and the server's proven-undispatched check. The UI does not claim an uncertain payment is recoverable. An agent cannot use investigator endpoints. No external dispute acceptance or contest call is exposed.

The risk page reads persisted operation assessments and bound evidence; it does not rerun neural inference. The separate original A6 console remains available for the four-layer synthetic demonstration. The new browser does not claim that native invoice descriptive observations alone prevent prompt injection.

## Browser validation, accessibility and performance

The script `scripts/phase10b_browser_check.py` provisioned an isolated synthetic SQLite database with no external payout runtime, launched the existing FastAPI app and installed Chrome, selected the trusted invoice, switched roles in the browser, completed the full local invoice lifecycle, then tried the same invoice again. The second proposal received the expected `invoice_already_allocated_or_settled` 403 and the database retained exactly one committed operation and one successful local effect. An investigator then opened a case and generated a package. The final run recorded 99 HTTP requests, zero application browser exceptions/console errors, zero unexpected application HTTP failures, no body overflow at the four tested widths, and zero external provider calls. Earlier runs intermittently saw three blocked external legacy-console font loads; fallback fonts rendered, and the final run had none. The original A6 console was opened and its main scenario control was visible, but the scenario button was not clicked because it would mutate the repository's separate demo state. Screenshots: `docs/upgrade/phase10b/browser/operations-{1366x768,1920x1080,768x1024,390x844}.png`, `contract-approval-1366x768.png`, `principal-approval-1366x768.png`, `duplicate-denied-1366x768.png`, `investigation-1366x768.png`, `evidence-package-1366x768.png`, and `legacy-a6-1366x768.png`. Screenshots were visually inspected. At 390 px, navigation scrolls horizontally and the operation table is intentionally scrollable; the details remain readable but dense JSON requires vertical scrolling. The navigation and rows are keyboard focusable, form fields have labels and focus styling. Automated contrast and screen-reader testing was not run.

The frontend uses zero new packages or build step. HTML/CSS/JS total 32,250 bytes of source; the browser check script and focused test add 18,763 bytes; screenshots occupy about 1 MB. No model download occurred. No synthetic benchmark latency or memory number is claimed as production performance. Browser checking requires installed Chrome and `websockets`, already present in the local environment; normal app usage does not require them.

## Verification and protected artifacts

Focused runs: **70 passed** for frontend, SDK and investigation before the trusted-choice API; then **4 passed** for the new scoped option endpoint and frontend checks. Full safe regression after the backend addition: **568 passed, 2 existing joblib/NumPy deprecation warnings, 0 failed, 0 skipped in 356.73 seconds**. The final role-switch UI change was checked with two consecutive passing Chrome runs and the frontend focused tests. JavaScript syntax, Python compilation and `git diff --check`: **pass**. The 428 immutable Phase 9C paths matched; the mutable audit DB remains a separately documented mismatch. No protected dataset, model or threshold was changed by this phase.

## Known limitations and Phase 11 readiness

- The invoice flow now offers scoped trusted local choices. The purchase flow still requires the operator to know fixture catalog IDs; there is no dedicated catalog choice endpoint. Arbitrary manual IDs cannot alter canonical server facts, but purchase usability is limited.
- The principal sees exact approval and evidence records, not a dedicated full-operation principal endpoint. Some views still use structured JSON rather than a fully tailored financial summary.
- No global operator reconciliation endpoint exists. Recovery is case-linked and principal-scoped. Offline provider-emulator reconciliation and uncertain-outcome resolution remain host workflows, not browser controls.
- The browser acceptance script covered successful invoice settlement, duplicate invoice denial and case/package creation. It did not drive every eight proposed demonstration scenario, every viewport interaction, evidence review/handoff, recovery, purchase, keyboard-only navigation or screen-reader behavior. Existing backend tests cover many of those security rules, but full browser acceptance for them remains open.
- Local HTTP Basic and in-memory identity switching are development-only. Production identity, CSRF design, shared rate limiting, database-enforced tenant isolation and independent audit anchoring need separate review.
- External Razorpay writes, real payments and external dispute submissions remain disabled. No Phase 11 deployment readiness claim is made.

The safe next step is to add a scoped catalog choice API and a principal operation detail, then expand browser acceptance across negative scenarios. Phase 11 should not begin real provider execution without an independent security and operational review.

## Startup

```bash
.venv/bin/python scripts/provision_sdk_demo.py --directory /tmp/razor-phase10b-demo
RAZOR_ENABLE_LOCAL_SIMULATION=1 RAZOR_LOCAL_FIREWALL_DB=/tmp/razor-phase10b-demo/local.sqlite .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/`. Use the configured development console Basic login, then read one role file in the newly provisioned directory and enter `tenant/subject` plus its secret in the scoped connection dialog. Keep role files private. `docs/upgrade/PHASE_10B_USER_GUIDE.md` gives the exact local sequence. The browser test can be repeated with `.venv/bin/python scripts/phase10b_browser_check.py --output /tmp/razor-browser-check` when installed Chrome is available.

## Final Git state

The branch remains `main` with the pre-existing dirty tree preserved. Initial status showed 16 tracked modifications plus many untracked upgrade directories and tests; the final `git status --short` contains 74 entries, including those pre-existing changes and Phase 10B files. Phase 10B added browser controls, the scoped trusted-choice read, a browser acceptance script, screenshots, a focused frontend test, this report, updated root documentation and the derived immutable manifest. No reset, stash, commit or push was made.
