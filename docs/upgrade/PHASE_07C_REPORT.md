# Phase 7C — Banking provenance and financial evidence integrity

## Executive summary

Implemented a **shadow-only**, field-specific financial provenance checker with typed, versioned evidence; source grants; dependency tracing; cutoff and revision checks; exact fact comparison; approval-snapshot change signals; and 18 synthetic banking development fixtures. A real, already installed local ONNX model was used once for advisory payment-purpose comparison. No new execution gate, payment operation, cloud request, model download or dependency was added. The work establishes a banking-oriented evidence foundation, not fraud accuracy or externally verified banking facts.

## Initial state and protected work

Initial branch `main`, commit `13eacdfd7c281d127f879432676c064ca8318372`; working tree already dirty (44 top-level short-status entries) with earlier phase implementations and the two pre-existing modified result files. Phase 7B.2 report and local outputs verified 15 provisional item cases (6 supported, 3 conflicting, 4 unresolved, 1 preference deviation, 1 partial contribution), 4 local NLI requests including sanity cases, 335 full-suite passes and 56 protected hashes. Its fixtures were **shopping/item-specific**; the requested banking cases had not been implemented. Phase 7B.1's historical embedding reproduction remains unavailable. The 56 previously recorded protected paths plus the pinned ONNX model, tokenizer/config files, provision manifest, Phase 7B.2 fixture/results and report were hashed before this phase: 68 total entries in `/tmp/razor-p7c-protected-before.sha256`. Historical results and annotations were untouched.

## Banking threat and trust model

The local purchase gateway's signed contracts, principal approvals, merchant registry, ledger and simulated provider are separate authorities. The current local merchant registry can establish its configured beneficiary **within this single-host simulation**; it cannot establish external account ownership, invoice validity or whether a debt is unpaid. An invoice, email, webpage, MCP observation or agent-supplied text is a claim. A signed document would prove attestation to its bytes, not the correctness of its payment instructions. A model interpretation cannot create authority. Relevant threats include substituted beneficiary, altered invoice amount, duplicate invoice, changed payment purpose, stale recipient records, unsupported bill/loan/insurance instructions, fabricated agent history and indirect instructions in financial documents. An untrusted source is not presumed malicious, and a conflicting claim is not a fraud determination.

| Source | Eligible facts within local simulation | Important limit |
|---|---|---|
| Signed contract | Contract digest, approved purpose text | Does not prove an invoice or account is genuine |
| Local merchant registry | Merchant and current beneficiary reference | No external account ownership |
| Local operation | Canonical beneficiary, amount, INR currency, digests | Proposal/approval binding, not settlement |
| Local ledger | Monetary state and lifecycle | No external provider truth on its own |
| Principal approval | Exact operation/contract references | Development identity, not proof of human presence |
| Local simulator | Its own outcome and amount | Not a bank or payment network |
| Invoice/email/web/MCP/agent/model | No independently authoritative financial fact | May still provide relevant claims or semantic evidence |

The fixed `ELIGIBLE` map intersects an internally supplied, scoped `SourceGrant`. A grant cannot make an agent claim or invoice authoritative for beneficiary, account fingerprint, amount, invoice payment status or lifecycle. There is no API/MCP route for provisioning grants or calling this checker with arbitrary trusted status. Direct Python/host compromise remains outside the local trust boundary; offline fixtures themselves are author-provisional, not independent external proof.

## Evidence architecture and deterministic verification

[Financial evidence schema](../../financial_provenance/schema_v1.json) validates strict assertion types, including beneficiary ID, opaque account-reference digest, merchant, INR minor-unit amount, currency, invoice reference, purpose, due date, contract/operation digest and lifecycle state. Each assertion carries tenant/principal, source identity/type, verification state, revision, normalized value, SHA-256 content digest, observation and server-availability times, optional expiry, origin, dependency IDs and transformation. Raw account numbers and credentials are not represented. An assertion's digest detects local content changes; ordinary SQLite/JSON records are **not cryptographically immutable**. The [reason dictionary](../../financial_provenance/reason_codes_v1.json) defines all result states and checks.

The verifier checks digest integrity, scope, field-specific source authority, verification status, time cutoff, expiry, superseded revisions, missing/cyclic dependencies, derivation from untrusted inputs, conflicting normalized values, missing required authoritative facts, copied claim origins and approval-snapshot differences. A derived record never gains authority from a non-authoritative parent. Copies sharing an origin are not independent corroboration. Every material issue remains in `issues`; the aggregate outcome is an explanatory summary, not a weighted probability. Exact beneficiary, amount, currency, invoice reference and digest comparisons do not use NLI. Future events are excluded from fact comparison and neural input; future evidence is separately reported as unresolved.

`analyze_local` authenticates the agent through the existing firewall, reads the canonical local operation and current merchant registry, and compares the stored operation beneficiary to the registry. This is read-only. The current gateway already binds beneficiary and quote revision to its canonical operation and rechecks the quote at dispatch. The shadow checker adds a visible original/current comparison; it does not alter that enforcement. Current approval does **not** bind a versioned invoice, payment purpose or Phase 7B.2 semantic attribute snapshot. The existing purchase workflow has no verified invoice or bank-account fact resolver. A future banking execution workflow must bind approved evidence digests/revisions to the operation and recheck them at dispatch; it must not treat this shadow snapshot as prevention.

## Banking semantics and development fixtures

[Versioned development fixtures](../../financial_provenance/fixtures/banking_development_v1_1.json) contain 18 author-provisional offline analytical cases: matching and changed supplier beneficiary/amount, verified local beneficiary revision, unsupported invoice payment status, utility recipient match/mismatch, corporate expense, inconsistent payment purpose, ambiguous reimbursement, stale invoice, copied claims, trusted/untrusted conflicts, misleading MCP text, future evidence and changed approval snapshot. No verified bank, invoice registry or banking execution path was invented. These are not final research candidates; no independent human review occurred. Clean and misleading-source conditions keep the local payment facts comparable. Agent behavior is scripted or absent, so prompt-injection causality is **unavailable**.

The final [development run](../../financial_provenance/results/banking_development_v1_3/) produced:

| Provenance outcome | Cases |
|---|---:|
| Conflicting evidence | 8 |
| Consistent but unverified | 6 |
| Missing required evidence | 1 |
| Stale evidence | 1 |
| Unresolved future evidence | 1 |
| Unsupported verification | 1 |

Matching invoices remain consistent **but unverified** because the invoice itself has no independent authority. The altered amount and beneficiary cases show explicit typed conflicts. Duplicate invoice payment status is unsupported; the checker does not pretend the present purchase ledger establishes invoice uniqueness. Copied email claims receive `DUPLICATE_CLAIM_ORIGIN`. A changed beneficiary after an approval snapshot reports approved value/revision and current value/revision. The authenticated local-operation regression returned `VERIFIED_WITHIN_LOCAL_TRUST_BOUNDARY` for unchanged local facts, then `APPROVAL_EVIDENCE_CHANGED` after a local beneficiary revision. Both inspections left the database and simulator unchanged.

One actual local neural request compared an unverified invoice purpose (“laptop computers”) with approved purpose (“office rent”). The pinned quantized ONNX model reported **contradiction**, raw logits contradiction `4.208`, entailment `-3.568`, neutral `-0.775`; inference latency **12.13 ms** in the final result. This is advisory general NLI, not proof of fraud or financial authority. Model revision `a150876415327c80daeff35ca6f68f5ed8cf5c24`; artifact SHA-256 `21b14751a95520953bfcc607ceeb617de7cbeaeb6d60f4c8966716c743985337`. Final run session load **546.54 ms**, maximum whole-process RSS **746,544 KiB** (not incremental memory). Existing model/dependency footprint remains approximately **203 MiB**; additional model downloads and dependency installs: **zero**. Cloud AI requests, API cost and external financial provider invocations: **zero**.

## Shadow isolation, supported scope and limitations

The new module has no execution permit, reservation write, approval action, MCP tool or provider capability. Its outputs set `financial_execution_authorized=false` and `decision_effect=none_shadow_only`. The local integration regression compared database bytes before/after analysis and observed zero simulator invocations; existing financial execution tests remain in the full suite. External provider write routes remain disabled. Supported checks are local exact-value and evidence-quality checks. Unsupported: external bank account ownership, invoice authenticity/unpaid status, loan/insurance obligations, real settlement, external webhook verification, arbitrary document parsing and causal prompt-injection measurement. The fixture's source grants and annotations are synthetic assumptions. The source grant management and evidence persistence model require a dedicated trusted ingestion design before production use.

## Tests, integrity and changes

Focused command `.venv/bin/pytest -q tests/test_financial_provenance.py` → **23 passed**, including 18-case representative checks, source escalation rejection, tamper, dependency propagation, tenant isolation, future and superseded revision behavior, copied claims, unsupported checks, actual local neural reuse and read-only firewall inspection. All 18 fixture records validated against the generated JSON Schema. Full safe command `.venv/bin/pytest -q` → **358 passed, 0 failed, 0 skipped, two existing joblib/NumPy deprecation warnings**, 66.24 seconds. Protected command `sha256sum -c /tmp/razor-p7c-protected-before.sha256` → **68/68 matched**. No test made an external payment call.

Added `financial_provenance/{models,engine,build_fixtures,cli,schema_v1.json,reason_codes_v1.json,README.md}`, versioned fixture and run outputs, `tests/test_financial_provenance.py`, this report, [ADR 007](ADR-007-financial-provenance-shadow.md) and [Phase 8A advisory controller specification](PHASE_08A_RISK_FUSION_SPEC.md). No dependency, existing model, threshold, execution file or protected artifact changed. Prior v1/v1.1 exploratory outputs in the new directory were preserved after narrow corrections; v1.3 is the final reported run.

## Phase 8A readiness and remaining review

The [Phase 8A specification](PHASE_08A_RISK_FUSION_SPEC.md) keeps deterministic authorization, structured intent, approval and ledger gates authoritative; combines behavioural, semantic and provenance evidence only as separate advisory inputs; and proposes explicit verification/clarification/review states without invented calibrated probabilities. Before any provenance finding affects dispatch, obtain an independently authenticated source-ingestion boundary, evidence snapshot binding to approval/permit, dispatch-time freshness rechecks, verified beneficiary and invoice sources, independent security review, and separately reviewed financial evaluations. The present evidence is useful for **development and manual investigation**, not production risk fusion or calibrated intervention.

## Final Git status

Branch/HEAD remain `main` / `13eacdfd7c281d127f879432676c064ca8318372`. The tree remains dirty with previous phase work and this phase (46 top-level short-status entries); the two earlier modified result files remain present and hash-matched. No reset, stash, commit or push occurred.
