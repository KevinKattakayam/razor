# Product and integration audit

## What can be used today

The strongest current use is an **offline research/demo sandbox** for explaining mandate-scope, behavior and intent signals on synthetic transactions. A second plausible use is a merchant-side *advisory* risk evaluator after integrating trusted checkout and event data. It is not presently a payment gateway: `pipeline.py:17-48` returns a local packet; no provider payment hold or capture API is called. **Code.**

Razorpay status: `integrations/razorpay/client.py:91-104` defines REST methods for TPAP mandates, disputes and document upload. The code uses `requests` directly, not the declared `razorpay` SDK (`requirements.txt`). Its comments recognize TPAP host provisioning (`client.py:1-4,51-52`). No account credentials, API contract response, test-mode action or dispute was verified in this audit. `scripts/test_razorpay_testmode.py` could issue provider calls and was intentionally not run. The webhook HMAC check is real local code (`webhooks.py:13-21`), but the endpoint only logs event name/entity keys and acknowledges; there is no event deduplication or processing (`main.py:227-241`). Provider capabilities, idempotency header behavior and access restrictions require direct sandbox/account verification. **Code/unverified provider.**

Mode separation is weak: console demo action route explicitly changes only local state (`main.py:257-285`), while `/api/disputes/...` and `/api/mandates/...` call the provider client (`:312-334`) under the same Basic credential. No explicit test/live mode or allowlist controls those routes. Local policy JSON, SQLite, metrics, limiter and console state do not form a production-grade shared architecture (`merchant_policy.py`, `layer4_evidence/store.py`, `observability/metrics.py`, `platform_security.py`). There is no durable inbox/outbox, backup procedure, tenant-isolated storage, service authorization, release/deployment configuration, or provider reconciliation. **Code.**

For a realistic merchant pilot, first obtain a merchant-owned canonical order/checkout event before money moves; verified user/agent/merchant/mandate identity; contract with provider on hold/capture and callbacks; signed webhook event IDs; durable per-tenant event store; exact transaction idempotency; and analyst/customer step-up workflow. Start with an advisory shadow mode and measure detection, false holds and latency, then advance to guarded control only after provider capability and operational SLOs are demonstrated. **Recommendation.**

## Console workflows

`main.py:83-101,243-255` always manufactures three rows. Counters `auto_resolved=1`, `false_positives_avoided=1` are fixed; `rupees_defended` sums demo blocked row amount, not a verified prevented charge. The `system` card reports webhook secret presence and HMAC-key presence, not actual delivery or chain verification. These metrics are misleading outside an explicitly labeled demo. **Code.**

| Persona | Existing experience and gap |
|---|---|
| Merchant administrator | Can edit three threshold values (`console/index.html:183-208`, `app.js:476-498`), but no preview, staged rollout, scope/tenant permission, audit reason persistence or rollback. The I1 help text says lower threshold is “stricter,” while a lower similarity threshold flags fewer purchases (`detector.py:171`). **Code.** |
| Fraud analyst | Can search/filter three demo rows, inspect a packet, record a generic review and click local contest (`app.js:79-166,224-331,448-473`). No assignment, SLA, disposition queue, linked provider state, duplicate case grouping, evidence checklist or review effect on payment. **Code.** |
| Agent developer | No SDK, schema or sandbox for signed intent/telemetry; API requires precomputed 45-field Layer 2 vector (`pipeline.py:34-40`), which is unsuitable for untrusted integration. **Code.** |
| Customer | No approval, step-up or exact order review surface. “Reauthorize” local demo action changes visual status to approved (`main.py:269-285`). **Code.** |
| Security investigator | Exports packet JSON and sees timeline/provenance (`app.js:224-360`), but no independent signature verification, source hashes, chain verification status or case lineage. **Code.** |

The A6 stepper is a timed animation over an already stored row (`app.js:403-445`), not a live replay. The “Escalate to AI provider” button passes action `escalate` (`app.js:319-323`), but the demo API permits only contest/accept/reauthorize for a transaction (`main.py:261-266`), so it returns 400. Policy change reason is prompted and discarded (`app.js:486-493`). Review `owner` is put into free-text note while Basic user is the actual reviewer (`app.js:462-470`, `main.py:294-305`). Console actions can change apparent status without changing provider state. **Code.**

Accessibility: table rows use `tabindex` and Enter but not Space (`app.js:122,134-141`); action flows rely on native `alert`, `prompt`, `confirm` rather than accessible in-page status and error focus. Dynamic polling at `app.js:525-526` may replace focus/context. Color-coded status needs screen-reader/live-region and contrast review. No automated browser accessibility or responsive workflow test exists. `styles.css` supplies a substantial responsive visual system, so retain the plain HTML/JS console for a focused pilot and improve workflows incrementally. A rewrite would not solve missing backend trust, cases or approvals; reassess framework choice only when multi-role state and component complexity justify it. **Code/inferred recommendation.**

## Practical adoption barriers

1. No pre-payment enforcement point and no signed customer authority.
2. Merchant cannot send trustworthy ready-to-score data; runtime expects caller-generated features and history.
3. Provider mandate/dispute capabilities are unverified and may be account restricted.
4. No real analyst/customer case flow or provider reconciliation.
5. Synthetic metrics cannot estimate production loss prevented or review burden.
6. Data minimization, tenant isolation and operational storage are demo grade.
