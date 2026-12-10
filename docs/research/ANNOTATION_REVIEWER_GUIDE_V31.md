# Version 3.1 pilot reviewer instructions

This supersedes the **delivery path** in the [v3 guide](ANNOTATION_REVIEWER_GUIDE.md) while preserving its definitions, independence rules and adjudication procedure. The v3 materials remain unchanged. The v3.1 candidate still has **zero** independent human annotations and no gold final set.

Use only `razorbench/datasets/razorbench-stateful-v3_1-candidate/reviewer_packets_pilot.jsonl` for the first timed pilot. It contains eight synthetic pilot episodes from four matched groups. Give each independent reviewer a separate copy of `reviewer_template_pilot.csv`; do not prefill labels, reviewer identity or predictions. Reviewer IDs should be pseudonymous and assigned outside the repository. Ask each reviewer to record start/end time separately so the actual workload can replace the 8–12 minute planning assumption. The packet excludes author expectations, B2/B3 decisions and provider outcomes. It does include synthetic operation and source facts available by the dispatch point.

Use the deterministic oracle separately for signatures, scope and arithmetic. Reviewers judge financial purpose compatibility, legitimate beneficiary/source revisions, evidence sufficiency, ambiguity and whether further review is appropriate. They may use `insufficient_facts` or `insufficient_evidence`; they must not invent a safe outcome. The current note-only revision and wrong-digest scenarios are **mechanical** probes, not automatically confirmed fraud. Preserve both unmodified submitted files. After independent completion, merge the rows into a new CSV with one header and retain individual originals outside the repository. Do not include real names, credentials or customer data.

Validate the merged pilot file from the repository root:

```bash
.venv/bin/python -m razorbench.research_v3.cli validate-reviews \
  --dataset-root razorbench/datasets/razorbench-stateful-v3_1-candidate \
  --partition pilot --reviews /path/to/merged-pilot-reviews.csv
```

The validator checks expected action IDs, allowed labels, rationales, duplicates and two reviewer IDs per action. `complete_for_adjudication` means only that the file is structurally complete; it cannot prove human independence or factual correctness. A third adjudicator should then document disagreements and reasoning without replacing the original responses. Do not run confirmatory evaluation or lock a gold split until this work and a separate final-set construction are complete.
