# Architecture

## Runtime flow

The service treats a transaction as independently explainable decisions. Layer 1 receives a transaction, mandate snapshot, identity registry, and recent mandate timestamps. It returns a verdict, failed checks, evidence, and mandate snapshot. Layer 2 converts the session-event timeline and prior mandate history into fixed feature columns, then returns a risk score, behavioural verdict, and ranked factors. Layer 3 compares the stated mandate purpose with a cart description, evaluates immediate external-source provenance, scans ingested content for injection structures, and evaluates its escalation triple using only earlier mandate transactions. Layer 4 combines those outputs with the timeline and produces a packet, disposition, and deterministic liability route.

## Decision precedence

`fraud-contest` wins when Layer 1 V6 identity attestation fails or Layer 2 has a replay signal. Next, any Layer 1 scope failure becomes `merchant-should-accept`. A valid mandate with Layer 3 flagged becomes `escalate-to-provider`; otherwise it is `merchant-defensible`. This is rules code, not an LLM decision. `suspicious` Layer 2 behaviour with clear authority and intent becomes `pending re-authorization`, preserving a recovery path for legitimate traffic.

## Evidence and narratives

Packets contain the transaction, mandate snapshot, all three trails, full ordered session timeline, liability determination, disposition, and action outcome. Narrative generation is separate from routing: the LLM receives the packet as its sole source, is instructed not to infer missing facts, and the exact prompt is stored with the output. Without credentials, the packet records `not_generated` rather than fabricating prose.

## External actions

The Razorpay wrapper uses environment credentials, a local idempotency key/cache per state-changing request, exponential retry for transient statuses, and a circuit breaker. TPAP mandate base URL is configurable because the mandate interface is bank/account provisioned; disputes use the standard Razorpay host. Auto-pause is attempted only for an active mandate with `fraud-contest` or `escalate-to-provider`, and only when the caller supplies required TPAP payload fields.

## Observability and quality gates

Decision boundaries emit structured `layer1_decision` through `layer4_decision` events. `observability.metrics` maintains rolling in-memory verdict and false-positive counters. The frozen mandate split prevents leakage. `check_layer2_regression.py` rejects candidate models that reduce frozen-holdout precision or recall, while `tests/adversarial/` must pass before an intent-layer change is accepted. `tests/chaos/` verifies malformed inputs and out-of-order events fail closed.

## Local financial operations workspace

The newer `/razor.html` workspace is separate from the original `/index.html` A6 console. In an explicitly enabled loopback simulator it drives signed financial contracts, evidence-bound principal approval, atomic reservation, local simulated execution, investigator cases and versioned evidence packages through `/v1/local/*`. A scoped read-only endpoint offers eligible synthetic invoices and matching agent contracts, but proposal and dispatch revalidate all authoritative facts. Agent, principal and investigator credentials are entered separately and held only in browser memory; the server enforces role and tenant scope on every request. The legacy console Basic guard is development authentication, not production identity. External provider execution and external dispute submission remain disabled. See the [Phase 10B frontend architecture](docs/upgrade/PHASE_10B_FRONTEND_ARCHITECTURE.md) and [API integration guide](docs/upgrade/PHASE_10B_USER_GUIDE.md).

Phase 11's `scripts/run_demo.py` makes this a reproducible **local** launch: it provisions a new isolated financial SQLite database, separate role files, A6 state, audit SQLite and merchant policy store, then binds Uvicorn to loopback. Restart requires its marker and `--reuse`; no reset is provided. `GET /health` tests process liveness only, while authenticated `GET /v1/readiness` checks the selected local SQLite file read-only. It does not load the optional ONNX model or verify historical audit authenticity. The legacy console uses system fonts and same-origin assets; external payment/dispute writes remain prohibited. See the [Phase 11 report](docs/upgrade/PHASE_11_REPORT.md).

## System and trust boundaries

```mermaid
flowchart LR
  Agent[Financial agent] --> SDK[Python SDK / REST / MCP]
  Principal[Separate principal] --> API[FastAPI local API]
  Investigator[Investigator] --> API
  Operator[Operator] --> API
  Source[Trusted-source administrator] --> API
  SDK --> API
  UI[Operations workspace] --> API
  API --> Auth[Role and tenant authorization]
  Auth --> Intel[Four-layer intelligence and advisory controller]
  Auth --> Kernel[Signed financial authority and execution kernel]
  Kernel --> DB[(Local SQLite authority, evidence and ledger)]
  Kernel --> Sim[Local simulator / offline provider emulator]
  Intel --> Cases[Cases, timelines and evidence packages]
  Sim -. external payment writes disabled .-> Provider[Payment-provider boundary]
```

Each role has a separate development credential. Browser visibility does not grant server authority. Trusted invoice, beneficiary and catalog records are scoped server-side; a caller's description or price cannot replace them. The provider boundary remains closed for this local release.

## Evidence-bound financial execution

```mermaid
sequenceDiagram
  participant A as Agent
  participant R as Razor API
  participant E as Trusted evidence store
  participant P as Principal
  participant L as Ledger / permit store
  participant S as Local simulator
  A->>R: Propose invoice or catalog operation
  R->>E: Resolve canonical facts and snapshot digest
  R-->>A: Operation and advisory findings
  A->>R: Request approval
  P->>R: Review exact operation and evidence digest
  P->>R: Approve with operation and reviewed evidence digests
  R->>E: Verify snapshot and freshness
  R->>L: Persist approval, reserve limits and obligation
  A->>R: Request controlled execution
  R->>E: Recheck revisions and dispatch freshness
  R->>L: Consume single-use permit and authorize dispatch
  R->>S: Simulated payment with stable identity
  S-->>R: Committed, uncertain or failed outcome
  R->>L: Persist outcome and exposure
```

The principal's reviewed evidence digest is mandatory for positive evidence-bound transaction approval. Approval is not dispatch: revision, authority, permit and allocation checks still apply. The local kernel uses SQLite immediate write transactions as its single-host coordination point; it does not provide distributed transaction safety.

## Lifecycle and investigation

```mermaid
stateDiagram-v2
  [*] --> Proposed
  Proposed --> AwaitingApproval
  AwaitingApproval --> Approved
  Approved --> Reserved
  Reserved --> DispatchAuthorized
  Reserved --> Recovered: proven undispatched only
  DispatchAuthorized --> Committed: confirmed local effect
  DispatchAuthorized --> Uncertain: ambiguous outcome
  Uncertain --> Reconciled: authenticated outcome evidence
  Committed --> Reversed: supported reversal event
  Proposed --> Denied: mandatory restriction
```

The diagram groups implementation states for orientation; API records use their own canonical state names. Investigation synchronization correlates financial events into tenant-scoped persistent cases. Timelines and exact exposure records feed versioned evidence packages with local integrity verification. Case closure and evidence review cannot authorize payment or release uncertain exposure. Package integrity does not prove the truth of an external source or legal admissibility.

## Research boundary

The separately versioned `razorbench/research_v3/` harness is **not** part of the operational execution gateway. It compares scripted B1 mandate-only, B2 stateful policy, B2R source-revision-binding policy and B3 evidence-digest-binding policy using synthetic facts. The [Phase 14F conclusion](docs/research/PHASE_14F_EXPLORATORY_RESEARCH_CONCLUSIONS.md) found no demonstrated meaningful B3 security advantage over fair B2R in the bounded development assessment. The 96-state check is not a formal equivalence proof. Research native-invoice proposal, exact allocation and persisted reservation semantics are incomplete relative to the operational gateway; independent annotations and confirmatory evaluation do not exist. The [claims register](docs/research/PHASE_14F_CLAIMS_REGISTER.md) keeps engineering behavior separate from research hypotheses.
