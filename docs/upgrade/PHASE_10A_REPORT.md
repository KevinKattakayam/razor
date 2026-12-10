# Phase 10A — Financial operations workspace

## Executive summary

The main `/` entry now opens a lightweight Razor operations workspace at `/razor.html`. The original A6 console remains available at `/index.html`. The new workspace uses the scoped local API to show persisted operations, principal approvals, investigations, saved risk evidence, financial lifecycle state and platform capabilities. It never presents a demo fixture as a live payment. This is a functional read-only Phase 10A slice, not the complete interactive banking platform described in the prompt.

## Phase 9C prerequisite verification

Phase 9C's final report is absent. Its implementation is present: `sdk/`, `razor_mcp/financial_server.py`, the developer API routes in `execution_firewall/developer_api.py`, 72 recorded focused passes, an actual SDK demonstration result, and a 429-path protected manifest. Current focused SDK and investigation tests: **67 passed** when loopback socket permission was available. The earlier sandbox run had one failure and four errors because binding `127.0.0.1` was denied; the same tests then passed with local socket access. This establishes the read APIs needed by the dashboard, but does not assert Phase 9C's final audit was completed.

## Previous frontend and design decision

The previous screen is a single long ATRL page with three synthetic example transactions and controls for its own local demo state. It cannot represent the newer signed authority, native invoice, approval, investigation or reconciliation workflows. Phase 10A uses plain ES modules, HTML and CSS served by the existing FastAPI process. This adds zero runtime packages, zero build step and no second server. It preserves the existing Basic console guard and keeps scoped local financial credentials in tab memory, supplied separately by the human operator. It does not store them in localStorage or expose principal credentials to agent views.

## Application architecture and pages

The new shell has persistent navigation, environment label, role identity, keyboard reachable controls, responsive tables, focused details, loading/empty/error messages and a reconnect dialog. Page-to-API mapping:

| Page | API | Access and interpretation |
|---|---|---|
| Overview | `/v1/local/overview/operations`, `/v1/local/principal/pending-approvals`, `/v1/local/investigations/cases` | First bounded page only; exact integer minor-unit amounts grouped by currency; committed local operations only in volume. |
| Transactions & Payments | `/v1/local/overview/operations` | Scoped operation summaries; search/filter and details. |
| Approvals | `/v1/local/principal/pending-approvals`, `/v1/local/approvals/{id}` | Principal read-only; exact bound facts shown for inspection. |
| Risk Intelligence | Operation summaries; agent-only `/operations/{id}/assessment`, `/evidence` | Saved observations only; no invented universal fraud score. |
| Investigations / Evidence | `/v1/local/investigations/cases`, `/{id}`, `/timeline`, `/history` | Principal/investigator scope; source-backed case evidence and version references. |
| Reconciliation | Operation reservation states | Read-only lifecycle projection. Full provider reconciliation remains host-only. |
| Developer / Health | `/v1/local/capabilities`, `/health`, `/docs` | Actual supported types and execution policy. |
| Original A6 Console | `/index.html` | Original four-layer synthetic demonstration. |

## Working functionality and boundaries

Navigation, scoped login, logout/switch identity, operation search and state filter, detail inspection, case inspection and API error states are implemented. Principal approvals are intentionally read-only: the browser has no reviewed principal decision workflow that safely binds the exact digest/evidence and idempotency identity. Native invoice proposal and execution are available through the existing local API/SDK and scripts, not in this browser. No external provider write is exposed. There is no fake settlement or cross-principal aggregate.

The overview denominator is the first 50 scoped operation summaries; its label states that. Committed volume sums only records with `state=COMMITTED` and reports each currency separately. It excludes denied attempts and does not present attempted value as saved money. The connected identity determines the visible scope. Empty states instruct the user to provision a local scenario rather than fabricating records.

## Security, accessibility and performance

The UI inserts untrusted financial and case data using `textContent` and never interpolates it into HTML. Scoped credentials are held only in memory, discarded on identity switch, and sent to the existing loopback local API with Basic authentication. The console's own existing Basic guard remains in place. Server-side role and principal checks remain authoritative. Navigation, tables and dialogs support keyboard focus, headings and text status. At widths below 800 px the rail becomes horizontal navigation and tables scroll in their containers. Browser viewport, console, network and screenshot validation remain to be performed; no screenshots are claimed.

The frontend introduces no dependencies or build storage. API calls are on navigation and detail selection rather than interval polling or repeated model inference. Each list is bounded to 50 records. No browser performance numbers are claimed without inspection.

## Protected artifact and regression verification

Phase 9C manifest inspection found **428 of 429** entries matching; the mismatch is `results/evidence_audit.sqlite`, an ignored, mutable local audit database. It was already present and was not reset. Historical datasets, model files and frozen results were not edited for this phase. The original 68-path historical manifest remains unavailable. Focused SDK/investigation run: **67 passed**. Full safe regression: **564 passed, 2 existing joblib/NumPy warnings, 0 failures, 0 skips** in 248.14 seconds. JavaScript syntax, Python compilation, route and asset existence, and `git diff --check` passed.

## Known gaps and Phase 10B

Phase 10B needs a reviewed principal browser approval flow with exact fact/digest display and fresh reinspection, a separate agent proposal/execute session, a safe role change experience, authoritative contract/beneficiary/obligation read APIs, a global reconciliation projection, evidence package download/verification controls, bounded pagination UI, native demo scenario provisioning that cannot touch an operator DB, and production authentication/CSRF design. The current console uses Basic auth with browser-managed caching; switching scoped identities does not clear the separate legacy console Basic cache. External financial execution and dispute submission remain disabled.

## Startup and manual browser verification

Provision a new synthetic directory and keep its role files private:

```bash
.venv/bin/python scripts/provision_sdk_demo.py --directory /tmp/razor-phase10a-demo
RAZOR_ENABLE_LOCAL_SIMULATION=1 RAZOR_LOCAL_FIREWALL_DB=/tmp/razor-phase10a-demo/local.sqlite .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/` and authenticate to the console with its configured development Basic credentials. Connect using one of the separate scoped credentials in the generated role files. Verify overview, navigation, operation filters/detail, principal approval list, case list/detail, role denial, identity switch, original A6 console, and widths 1366×768 and 1920×1080. Record browser console/network errors and screenshots in a later validation pass.

Initial Git branch was `main`, ahead of `origin/main` by two commits, with many pre-existing modified/untracked files, including the prior upgrade implementation. Final status retains those changes and adds `console/razor.html`, `console/razor.css`, `console/razor.js`, this report and the root route edit in `main.py`. This phase did not reset or stash them. Browser tooling reported `browser access host is unavailable`; screenshot, viewport and browser network validation are **not verified**. Screenshot locations: none.
