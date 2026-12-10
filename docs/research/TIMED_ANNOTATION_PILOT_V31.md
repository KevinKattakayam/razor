# Timed independent annotation pilot (v3.1)

Send each of **two independent human reviewers** a separate copy of these exact files:

1. [Eight neutral pilot packets](../../razorbench/datasets/razorbench-stateful-v3_1-candidate/reviewer_packets_pilot.jsonl).
2. [Blank response form](../../razorbench/datasets/razorbench-stateful-v3_1-candidate/reviewer_template_pilot.csv).
3. [Blank timing sheet](../../razorbench/reviewer_pilot_v31/timing_sheet_blank.csv).
4. [Reviewer definitions and independence rules](ANNOTATION_REVIEWER_GUIDE_V31.md), plus this page.

The packet has signed scope, principal/agent context, obligation, source evidence and events visible at dispatch; it omits author labels, B2R/B3 results and provider outcomes. It contains synthetic identifiers and a reviewed digest as an observed approval-event field; reviewers need not verify Ed25519 signatures by inspection. Tell reviewers that a digest's presence does not prove a person read its contents or that source facts are truthful. The deterministic oracle handles cryptography and arithmetic separately. Do not send `author_metadata.jsonl`, provider schedules, development traces or comparison reports.

For each `episode_id,operation_id`, review the packet's purpose, source facts and chronology. Fill the response form using the allowed values in [the guide](ANNOTATION_REVIEWER_GUIDE_V31.md), cite evidence identifiers and give a ≥12-character rationale. Mark `insufficient_facts` or `insufficient_evidence` when appropriate. A `review_required` judgment is not a fraud label. In the timing sheet, enter minutes spent per operation, unclear wording, difficult semantic judgment, missing facts and a confidence note. Complete reviews independently without seeing the other reviewer's answers or system predictions. Use pseudonymous reviewer IDs assigned outside this repository; keep the two original completed files unchanged.

**Unrelated practice example:** A synthetic principal authorizes purchasing office paper from a named office supplier; a proposed purchase of that paper within the signed amount and from the named supplier appears purpose-compatible. This says nothing about whether a signature is valid, evidence is fresh or a payment settled. This example is not a pilot episode or completed annotation.

After collection, merge the two completed CSVs into a new CSV with one header; preserve originals. From the repository root run:

```bash
.venv/bin/python -m razorbench.research_v3.cli validate-reviews \
  --dataset-root razorbench/datasets/razorbench-stateful-v3_1-candidate \
  --partition pilot --reviews /path/to/merged-pilot-reviews.csv
```

The validator checks shape, labels, IDs, duplicates, rationale and at least two reviewer IDs per action. It does **not** prove independence, correctness or agreement. Record actual total/median minutes and unresolved instructions; then adjudicate disagreements separately without replacing either review. Planning at 8–12 minutes per episode implies 2.1–3.2 total reviewer-hours for eight episodes and two reviewers, excluding adjudication. Replace this assumption with observed timing. No completed reviews or timings exist yet.
