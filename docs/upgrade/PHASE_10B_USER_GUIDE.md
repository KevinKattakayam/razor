# Razor local operations guide

## Start an isolated demonstration

From the repository root, install the existing requirements in the documented Python environment, then run:

```bash
.venv/bin/python scripts/provision_sdk_demo.py --directory /tmp/razor-phase10b-demo
RAZOR_ENABLE_LOCAL_SIMULATION=1 RAZOR_LOCAL_FIREWALL_DB=/tmp/razor-phase10b-demo/local.sqlite .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
```

The directory must be new. The script creates an isolated synthetic database and private `agent.json`, `principal.json` and `investigator.json` files. It never resets an existing operator database. Open `http://127.0.0.1:8000/`, pass the development console Basic prompt, and connect a scoped identity using `tenant/subject` and the corresponding secret from its role file. **Do not paste secrets into URLs or developer tools.** Role switching clears the scoped secret in page memory, but it does not clear the browser's separate console Basic cache.

## Guided invoice payment

1. Connect as the **agent**. On Transactions & Payments, choose the eligible trusted local invoice, click **Use selected invoice**, then **Request signed contract approval**. In the provisioned fixture this selects contract `invoices`, revision `1`, and obligation `inv-1`.
2. Switch to the **principal** identity. In Approvals, open the contract request. Read the signed scope and digest, then approve it with explicit confirmation.
3. Switch to the **agent**. Propose the invoice with the displayed stable operation ID. The server derives ₹100.00, the synthetic destination and the bound invoice. Inspect operation detail and evidence. Click **Request principal approval**.
4. Switch to the **principal**. Open the transaction approval. Read amount, beneficiary, destination, invoice, authority and evidence digest; approve the exact snapshot.
5. Switch to the **agent**. Open the operation, click **Prepare reservation**, then **Execute local simulation**. The operation list and detail should show `COMMITTED`. A write timeout is an unknown outcome; inspect the existing operation ID before any retry.

This is a local synthetic effect. No banking payment or Razorpay write occurs. The browser never supplies the authoritative amount or destination.

## Guided catalog purchase

Connect as the agent and select **Use selected product** under **Trusted local choices**. The scoped catalog lists the server's product, price, currency, bound quantity, matching signed authority and obligation. Request approval for that signed contract; switch to the principal to approve its exact snapshot. Return as the agent, select the product again and propose it. Request the separate operation approval, switch to the principal to inspect and approve the exact financial and evidence snapshot, then return as the agent to prepare and execute the local simulation. In the provisioned fixture the choice is `office-shop / paper`, quantity `1`, contract `purchase-budget`, operation `purchase-1`. The server rechecks product scope, price, revisions, authority and approval at proposal and dispatch. Reuse the same operation ID when inspecting an uncertain write outcome.

## Investigation and evidence

Connect as **investigator**. In Investigations, synchronize local observations or enter the committed operation ID and a reason to open a scoped `SUPPLIER_PAYOUT` case. Open the case to inspect its timeline and recorded actions. Add a note, finding, verification request or permitted state transition with the current case version. Generate a package, verify it and export its JSON. Review is available only when the package has required evidence; a later case change may require a new review. **Simulate local handoff** changes only local package state; it does not submit a dispute to a provider.

Connect as **principal** to inspect a case and its response eligibility. Recovery asks for a linked operation ID and reason. The server releases only a proven-undispatched reservation. A committed or uncertain payment cannot be released by closing a case. No generic release-funds control exists.

## Supported pages and API integration

| UI feature | Actual endpoint | Browser role |
|---|---|---|
| Overview and operation list | `GET /v1/local/overview/operations` | Agent, principal, investigator (scope differs) |
| Trusted invoice and signed authority choices | `GET /v1/local/agent/proposal-options` | Agent only; read-only, bounded fixture snapshot |
| Trusted catalog products and signed authority choices | `GET /v1/local/agent/catalog-options` | Agent only; read-only, tenant-scoped and bounded fixture snapshot |
| Contract approval request | `POST /v1/local/contracts/{id}/{revision}/approval-requests` | Agent |
| Invoice proposal / catalog purchase | `POST /v1/local/invoice-payments`, `POST /v1/local/operations` | Agent |
| Operation detail / assessment / evidence | `GET /v1/local/operations/{id}`, `/assessment`, `/evidence` | Agent; evidence also principal through bound approval |
| Transaction approval request | `POST /v1/local/operations/{id}/approval-requests` | Agent |
| Principal queue and decision | `GET /v1/local/principal/pending-approvals`, `GET /v1/local/approvals/{id}`, `POST .../decide` | Principal |
| Reservation / local execution | `POST /v1/local/operations/{id}/prepare`, `/execute` | Agent |
| Case intake and actions | `POST /v1/local/investigations/sync`, `/cases`, `/cases/{id}/actions` | Investigator |
| Case detail, timeline and history | `GET /v1/local/investigations/cases/{id}`, `/timeline`, `/history` | Investigator, principal |
| Evidence preparation, review and verification | `POST /v1/local/investigations/cases/{id}/packages`, package actions; `GET` package and `/verify` | Investigator writes; principal reads |
| Recovery | `GET /v1/local/investigations/cases/{id}/response-eligibility`, `POST .../reservation-recovery` | Principal recovery only |
| Original A6 console | `/index.html` | Separate legacy console |

All local financial endpoints require loopback and opt-in simulator configuration. The list is bounded; overview numbers describe only the first page and separate currencies. Saved advisory findings do not authorize a payment.

## Browser verification checklist

- Confirm console Basic authentication and scoped identity connection, rejection and switch.
- Navigate all pages; check operation search/filter, detail, approval, case timeline and evidence.
- Run the five-step invoice flow and verify one local committed effect, no duplicate on status inspection.
- Try agent credentials on principal/investigator actions; expect server denial.
- Verify stale approval/evidence and duplicate invoice denial with isolated backend scenarios.
- Generate, verify, export, review and return a package; confirm old version remains available.
- Attempt recovery for a committed or uncertain operation; expect denial.
- Check browser console/network errors, focus, labels and table scrolling at 1366×768, 1920×1080, 768×1024 and 390×844.
- Open `/index.html` and run the original A6 demonstration.

The Phase 10B.1 Chrome run covers the positive invoice and purchase paths, duplicate-invoice denial, separate principal approvals, investigator package creation, an agent's server-rejected principal request, a simulated browser transport loss and the isolated original A6 walkthrough. Its output and screenshots are under `docs/upgrade/phase10b1/browser/`. Backend tests cover stale evidence and package tampering; they are not claimed as browser-verified.
