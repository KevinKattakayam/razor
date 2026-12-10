# Razor — Agentic Financial Execution Assurance and Security Platform

> **A local agentic financial execution firewall that binds signed authority, trusted evidence and separate human approval before simulated payment, then explains behavioural and intent risk.**

Razor supports native supplier invoice payments and catalog purchases in an isolated local simulator. It combines deterministic financial controls with advisory fraud intelligence, persistent investigations, versioned evidence packages, a lightweight operations workspace, a Python SDK and a local MCP interface. **It does not move real money.**

![Validated Razor operations workspace](docs/upgrade/phase13a/browser/operations-1366x768.png)

The [Phase 13A engineering evaluation](docs/upgrade/PHASE_13A_FINAL_ENGINEERING_EVALUATION.md) records the current source state, installation and validation limits. [Architecture](ARCHITECTURE.md) and the [local demonstration guide](docs/upgrade/PHASE_13A_DEMO_GUIDE.md) cover the implementation and operator steps.

## Why this matters

Agentic checkout protocols intentionally leave merchant fraud modelling outside their scope: the Agentic Checkout RFC names PSP authorization/capture and fraud-model details as out of scope, while keeping orders and payments on merchant systems. [ACP Agentic Checkout RFC](https://github.com/agentic-commerce-protocol/agentic-commerce-protocol/blob/main/rfcs/rfc.agentic_checkout.md)

That creates a hard inversion for legacy fraud controls. Device, IP, clickstream, and behavioural signals often describe the agent—not its human principal—so legitimate automation can look bot-like while a hijacked agent can execute a perfectly normal session. The operational consequence is a choice between false positives and losses: a 500-leader fraud/risk/security survey reports difficulty distinguishing legitimate from malicious automation and identifies unclear liability as an agentic-commerce risk. [Darwinium’s 500-leader survey](https://www.darwinium.com/navigating-agentic-commerce-2026-report)

One relevant failure mode is **indirect prompt injection**: an agent reads attacker-controlled instructions in external content, then performs an action unrelated to its original task. INJECAGENT evaluates 1,054 cases across 17 user tools and reports tool-integrated agents can be manipulated into harmful actions, including financial ones. [INJECAGENT research](https://aclanthology.org/2024.findings-acl.624/)

This project answers four distinct questions: **was it authorized, did the session behave normally, did the outcome still match the user’s purpose, and what evidence supports the response?**

## Architecture

```text
Agent session + cart + delegated mandate + prior history
                         │
                         ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ L1  Mandate verifier — amount, category, time, lifecycle, identity      │
│     pass/fail JSON reason trail                                           │
└──────────────────────────┬──────────────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ L2  Behaviour detector — sequence, timing, token reuse, velocity        │
│     risk score + contributing features                                    │
└──────────────────────────┬──────────────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ L3  Intent integrity — purpose/cart divergence, injection structures,   │
│     beneficiary novelty + high-value + timing escalation                 │
└──────────────────────────┬──────────────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ L4  Evidence + action — deterministic routing, evidence packet,          │
│     grounded narrative, step-up and local simulated response actions      │
└─────────────────────────────────────────────────────────────────────────┘
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for interfaces, precedence, and operational controls.

### Signed local financial workflows

The newer local execution firewall supports **supplier invoice payment** and **catalog purchase** against synthetic trusted records. Signed, versioned financial contracts bind principal, agent, operation type, scope, limits and evidence requirements. The agent proposes; a separately authenticated principal approves the contract and exact operation/evidence snapshot; the server reserves authority and issues a single-use permit before local simulated dispatch. Source revisions and approval freshness are rechecked at dispatch. Duplicate invoice allocation, uncertain exposure, recovery and reconciliation use the existing financial lifecycle rather than Layer 2/3 advisory scores as payment authority. Investigators can create cases, inspect timelines and verify versioned evidence packages. The independent [Python SDK](sdk/README.md) and local [MCP gateway](razor_mcp/) expose scoped interfaces; neither gives an agent principal approval rights. These local operations do not move real money.

## Why a mandate represents delegated authority

Razorpay does not expose a first-class “AI agent” object. We deliberately model delegation with a mandate because it is a user-approved, scoped, revocable grant: it has an amount rule, permitted categories, timing, lifecycle, and identity context. Layer 1 therefore verifies **authority**, not intent. This is an explicit abstraction—not a claim that the payment API itself understands an agent’s goal—and Layer 3 covers the remaining gap.

## The A6 demo: valid authority, hijacked goal

The core demo is A6, an injected-intent transaction. Its mandate is active, amount in-limit, and session normal, but a cart such as `cryptocurrency voucher, luxury watch, gaming console` no longer matches a grocery purpose.

![A6 demo sequence](docs/a6-demo-sequence.svg)

```bash
.venv/bin/python scripts/demo_a6_catch.py
.venv/bin/python scripts/demo_a6_evidence_packet.py
```

The browser console shows the same case as its first row: **L1 pass · L2 pass · L3 flagged · L4 escalate-to-provider**, with the packet, Layer 3 evidence, and narrative drill-down.

This is a scripted local scenario, not evidence that exposure to the injected content caused an autonomous agent to choose the transaction.

## Measured results

All results use the frozen, mandate-disjoint held-out split. These are **synthetic-data results**, not production fraud rates.

| Layer / metric | Result |
|---|---:|
| L2 precision @ 0.5 | 67.19% |
| L2 recall @ 0.5 | 56.95% |
| L2 F1 @ 0.5 | 0.6165 |
| L2 PR-AUC | 0.6111 |
| L2 ROC-AUC | 0.8674 |
| L3 I1 on A6 — precision / recall | 100.00% / 65.22% |
| L3 I4 on A6 — precision / recall | 37.50% / 4.35% |

| Attack class | Held-out total | L2 caught | Catch rate |
|---|---:|---:|---:|
| A1 consent replay | 38 | 5 | 13.2% |
| A2 spoofed identity | 24 | 24 | 100.0% |
| A3 over ceiling | 57 | 57 | 100.0% |
| A4 off-window/revoked | 66 | 38 | 57.6% |
| A5 slow drain | 48 | 48 | 100.0% |
| A6 injected intent | 69 | 0 | 0.0%* |

\*Expected: A6 deliberately retains normal behavioural signatures; Layer 3 owns that residual risk. Full methodology: [Layer 2 evaluation](results/layer2_evaluation.md), [Layer 3 evaluation](results/layer3_evaluation.json), [simulator schema](docs/simulator.md).

## Quickstart: isolated local release candidate

Requires Python 3.11+ and roughly 1.4 GB for the validated full development environment. The optional pinned ONNX model occupies about 92 MB when already provisioned. A normal local demonstration needs no Razorpay keys or paid API.

```bash
# From a clone containing the reviewed engineering release and research files.
cd /path/to/razor
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -c constraints-local-validated.txt
python scripts/run_demo.py
# Open the printed loopback URL; read separate credentials from the printed owner-only files.
# Ctrl+C stops the server. Restart with --directory PRINTED_PATH --reuse.
```

The SDK alone installed from source in a fresh offline venv during Phase 13A. A full fresh dependency install could not complete from the local cache, so these application installation steps remain to be independently validated before publication. The existing development venv passed `pip check` and the full suite. See the [evaluation](docs/upgrade/PHASE_13A_FINAL_ENGINEERING_EVALUATION.md).

### Interactive local financial workspace

The main `/` route opens the Razor operations workspace; `/index.html` keeps the original A6 console. `run_demo.py` creates a unique isolated synthetic database, audit store, A6 visual state and development identities. It binds only to loopback and clears provider/LLM credentials for that process. It never resets an existing directory. To choose a stable new directory:

```bash
.venv/bin/python scripts/run_demo.py --directory /tmp/razor-financial-demo
# Later: .venv/bin/python scripts/run_demo.py --directory /tmp/razor-financial-demo --reuse
```

Use the generated console Basic login, then connect one of the separate scoped identities in the owner-only role files. The agent can select a trusted invoice or catalog product; a different principal identity approves the signed authority and exact operation; the agent reserves and executes a **local simulated** effect; an investigator can verify an evidence package. No external payment or dispute write is enabled. See the [workflow guide](docs/upgrade/PHASE_10B_USER_GUIDE.md), [configuration reference](docs/upgrade/PHASE_11_CONFIGURATION.md), [local deployment guide](docs/upgrade/PHASE_11_DEPLOYMENT.md), and [Phase 10B.1 browser results](docs/upgrade/phase10b1/browser/result.json).

The simulator is reproducible, but **do not regenerate or modify `results/holdout_split.json`** once evaluation has begun. Doing so invalidates the reported metrics. For a new experimental dataset only:

```bash
python -m simulator.run --seed 42 --output-dir simulator/data
python -m layer2_detector.train
python -m layer2_detector.evaluate
python -m layer3_intent.evaluate
```

Before promoting a replacement Layer 2 artifact, gate it on the same frozen holdout:

```bash
python scripts/check_layer2_regression.py path/to/candidate.joblib
```

### Razorpay integration boundary

The repository contains a test-mode-ready client and a separate explicit probe, but the local release candidate never calls external payment or dispute write endpoints. Live test-account interoperability is unverified. A future separately authorized integration probe would require `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, a bank-provisioned `RAZORPAY_TPAP_BASE_URL`, account-specific TPAP fields and a test dispute:

```bash
python scripts/test_razorpay_testmode.py
```

The current console’s dispute and mandate response controls record **local simulated actions**; external provider writes are disabled. A Layer 4 narrative uses an OpenAI Responses call only when `OPENAI_API_KEY` and `OPENAI_NARRATIVE_MODEL` are set outside the offline launcher; its prompt contains only packet fields and is retained for audit.

## Validate the local release

```bash
.venv/bin/pytest -q tests/test_phase11_release.py
.venv/bin/pytest -q
.venv/bin/python scripts/benchmark_local.py --samples 3 --output /tmp/razor-performance.json
# Optional: installed Chrome and websockets are needed for the browser check.
.venv/bin/python scripts/phase10b_browser_check.py --output /tmp/razor-browser-smoke
```

These checks use temporary financial records. The benchmark reports local medians and observed maxima, not production throughput. See the [Phase 11 report](docs/upgrade/PHASE_11_REPORT.md) and [local release checklist](docs/upgrade/PHASE_11_RELEASE_CHECKLIST.md) for exact validation and unresolved boundaries. The optional ONNX backend is separately provisioned and hash-checked; normal startup does not download it.

The Phase 12B bounded security assessment closed P12A-01: positive transaction approval now requires the evidence digest shown to the separately authenticated principal. Its recorded full suite passed 574 tests before a later test-only addition; the [Phase 13A report](docs/upgrade/PHASE_13A_FINAL_ENGINEERING_EVALUATION.md) gives the final run against the intended working tree. This is a model-assisted local review, not independent security certification.

## Production-minded slice vs. roadmap

| Area | Implemented now | Designed / documented next |
|---|---|---|
| Secrets | Environment-only keys; committed `.env.example`; `.env` ignored | Vault/KMS rotation and least-privilege identities |
| Decisions | Structured Layer 1–4 trails and JSON decision events | Durable audit store and retention controls |
| Reliability | Local idempotency, retry/backoff, circuit breaker; fail-closed tests | Multi-region failover and live-dependency chaos |
| Safety | Step-up re-authorization; active-mandate pause guard; reviewer audit trail and notification queue | Human approval policies and delivery-provider integration |
| Model quality | Frozen split, regression gate, artifact metadata | Live drift dashboard and champion/challenger rollout |
| Adversarial coverage | Versioned SEO/hidden-text/payment-payload suite | Broader red-team and multilingual corpus |
| Compliance | Explicit minimization/scoped-design assumptions | Formal RBI/data-localization, PCI-DSS, legal mapping |

## Operational safeguards

The protected console/API sets response security headers, rejects production startup with the default demo credentials, applies separate read/action request limits, emits a request ID, and exposes an authenticated process-local metrics snapshot at `/v1/metrics`. The local audit store applies the configured retention window at startup. CI runs the complete test suite and the Layer 2 frozen-holdout regression gate; the local pre-commit hook runs the Layer 3 adversarial suite.

Incoming Razorpay events are accepted only through `/v1/webhooks/razorpay` after HMAC signature verification using `RAZORPAY_WEBHOOK_SECRET`. Audit writes form a per-merchant tamper-evident hash chain; production startup requires `AUDIT_HMAC_SECRET`, so a production audit record cannot silently fall back to an unkeyed hash.

The versioned API also supports real-time ingestion at `POST /v1/transactions/evaluate`: callers supply a transaction, mandate, prior transactions, session events, and a Layer 2 feature vector; it returns and audits the complete four-layer packet. Missing behavioural features fail closed rather than being guessed. Merchant administrators can inspect or tune bounded Layer 2/Layer 3 thresholds via authenticated `/v1/policies/current`; every policy update increments a version. A short screen-recording narration is ready in [docs/pitch-script.md](docs/pitch-script.md).

The original A6 console at `/index.html` auto-refreshes every five seconds and provides search/filtering, A6 guided replay, timeline and provenance drill-downs, review capture, evidence JSON export/print-to-PDF, policy controls, and system-health context. The new operations workspace loads scoped persisted records on navigation and after actions. External Razorpay execution and dispute submission remain disabled. Production should use an authenticated event stream and durable broker.

Operational response procedures are in [docs/runbook.md](docs/runbook.md) and [docs/incident-response.md](docs/incident-response.md). The new Population Stability Index (PSI) gate gives a reproducible drift check before promotion; it is not a substitute for real-traffic monitoring:

```bash
python scripts/check_feature_drift.py baseline_features.csv candidate_features.csv
```

## Honest limitations

- The simulator encodes the taxonomy; its results show synthetic separation, not real-world fraud-loss reduction.
- I1 uses a lightweight offline TF-IDF/domain-concept embedder for reproducibility. It needs merchant-catalog language, human-reviewed labels, and calibration before policy use.
- I3 is a regression net, not a complete prompt-injection defence; attackers can paraphrase, encode, or stage attacks over turns.
- Layer 2 does not catch A6 by design. The full system must be evaluated jointly on consented real traffic with known outcomes and false-positive costs.
- API rate limiting and metrics are process-local controls for the demo. A multi-instance deployment needs a shared rate-limit store, durable metrics backend, and monitoring/alerting.
- Local audit retention is a defensible demo mechanism, not a formal data-retention or deletion guarantee.
- The ingestion endpoint requires a trustworthy feature-extraction service upstream. In production, it should receive signed event streams and derive Layer 2 features server-side rather than accept feature vectors from an untrusted browser/client.
- Razorpay TPAP availability and required fields are account/bank provisioned. Live test-mode actions depend on provisioned credentials, UPI/device payloads, and a test dispute.
- Liability labels are operational routing recommendations, not legal determinations.
- Full fresh application installation and Docker build remain unvalidated. Production authentication, independent human security review, and external payment-provider interoperability remain unvalidated.
- The original 68-entry historical integrity manifest is unavailable; an earlier byte difference in the mutable audit database remains unexplained.

## Exploratory research conclusion

The [Phase 14F assessment](docs/research/PHASE_14F_EXPLORATORY_RESEARCH_CONCLUSIONS.md) concludes that the current development evidence does **not** establish a meaningful security advantage for B3 evidence-bound execution over a fair B2R source-revision-binding policy. In a bounded 96-state comparison, the arms agreed in 94 states; the two differences required content to change without a revision increment. This is neither a general equivalence proof nor a statistical efficacy result. Both arms can require renewed review for nonmaterial evidence changes. The research simulator lacks complete operational parity, the candidate partitions retain near-template overlap, and independent human annotations and confirmatory evaluation are absent. See the [claims register](docs/research/PHASE_14F_CLAIMS_REGISTER.md), [evidence inventory](docs/research/PHASE_14F_EVIDENCE_INVENTORY.md), and [reproducibility guide](docs/research/PHASE_14F_REPRODUCIBILITY_GUIDE.md).

Razor is finalized here as a **local financial security engineering project** with an honestly documented exploratory investigation. Any future scientific novelty or efficacy claim requires a separate focused prior-art review and independent evaluation; no additional research phase is implied by this release.

## Repository map

`layer1_verifier/` deterministic scope checks · `layer2_detector/` behavioural ML · `layer3_intent/` goal-integrity checks · `layer4_evidence/` packets/actions · `integrations/razorpay/` API wrapper · `console/` protected UI · `tests/` unit, adversarial, and chaos suites.

## Release and contributions

This repository is a controlled local engineering release. Review the [release inventory](docs/upgrade/PHASE_13A_RELEASE_INVENTORY.md) before packaging. A software license has not been selected, so redistribution rights should not be assumed. Security issues should be reported privately to the maintainer; do not include credentials or financial records in a public issue. Contributions should include focused regression tests and preserve the frozen research artifacts. See the [draft release notes](docs/upgrade/PHASE_13A_RELEASE_NOTES.md) for the engineering release boundary.
