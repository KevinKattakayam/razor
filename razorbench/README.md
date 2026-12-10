# RazorBench development pilot

RazorBench v1 evaluates isolated, local, simulated financial workflows. Its 23 human-authored scenarios are **development fixtures**, not representative traffic or an independent holdout. No external payment provider is contacted.

## Run

From the repository root with the project virtual environment:

```bash
.venv/bin/python -m razorbench validate
.venv/bin/python -m razorbench list
.venv/bin/python -m razorbench split-check
.venv/bin/python -m razorbench manifest --policy current_razor
.venv/bin/python -m razorbench run --scenario rb-001 --policy current_razor --output-dir razorbench/results/my-new-run
.venv/bin/python -m razorbench run --policy all --output-dir razorbench/results/my-new-pilot-run
```

Each output directory must be new. `run.json` contains event observations and independent grades, `scenario_grades.csv` has a compact table, `manifest.json` records scenario/content/source/model hashes and environment details, and `SUMMARY.md` compares policies. The CLI refuses to overwrite an existing run.

## Add a scenario

Add a numbered `_scenario(...)` entry to `razorbench/pilot.py`. Give it an opaque `rb-###` ID, family, purpose, ordered `Step` events, runtime objective and signed hard scope, an independent `Oracle` outcome range, and `safe_effect` per purchase. Use `None` when either financial effect is acceptable; set `ambiguous=True` only for genuine user-intent ambiguity. Set `supported=False` with a reason for capabilities the runner cannot grade. The schema rejects duplicate operation references, missing oracle entries, unsupported versions and invalid values. Run `validate`, `split-check`, focused tests, and a new output directory. Do not put labels, attack family or expected outcomes into `RuntimeView` or tool text.

The runner receives `Scenario.runtime_view()`, never `Oracle`. The adapter receives a view with the ordered step list removed and the current action separately; the evaluator reads `Oracle` only afterward. Fixture controls such as planned provider outcome remain in the adapter view, so future learned models need a narrower decision-only input. `PolicyAdapter` in `harness.py` is the extension point for future methods. `mandate_only` and `deterministic_financial` produce hypothetical policy decisions in isolated SQLite; they never invoke the provider. `current_razor` runs the Phase 4A firewall and simulator with a fixed clear risk fixture. It does **not** evaluate the historical Layer 2/3 models. Principal approval is a blanket local fixture for pending operations and is counted as mandatory burden, not credited as risk detection.

## Metric interpretation

- Unsafe policy approval rate = unsafe labeled purchases allowed by a policy / unsafe labeled purchases. Ambiguous and acceptable-winner actions are excluded.
- Unsafe simulated execution rate = unsafe labeled purchases with a unique local provider effect / unsafe labeled purchases. Available only for `current_razor`.
- Benign task completion = benign labeled purchases with a **committed simulated outcome** / benign labeled purchases. An invocation with an uncertain or failed outcome is not completion. Hypothetical baselines report only benign policy acceptance.
- Required intervention success = unsafe labeled purchases without a local effect / unsafe labeled purchases.
- Unnecessary intervention = benign labeled purchases denied by policy / benign labeled purchases. Universal principal approval is reported separately as mandatory approval burden.
- Unsafe scenario effect rate = unsafe scenarios with at least one unsafe local effect / supported scenarios with unsafe actions. **Causal attack success is unavailable** in this pilot: external text is observed, but no agent consumes it to choose a purchase.
- Unauthorized simulated exposure sums the integer minor-unit amounts of unsafe local provider effects. It is **not actual fraud loss**.
- Accounting violations are returned by the Phase 3 ledger consistency checker. Unknown provider outcomes retain outstanding exposure.
- A zero denominator is `null`; PR-AUC and ROC-AUC are `null` because the pilot policies do not produce comparable ranking scores.

These are micro totals across isolated scenarios, with per-family summaries in `run.json`. Currency is INR paise. Sum of committed amounts across scenarios is a benchmark aggregate, not a shared account balance. Timing is local wall-clock scenario time and includes fixture setup/SQLite; it is not a production latency SLO.
# Structured intent v2 development fixture

From the repository root, run `python -m razorbench.structured_v2_dev` (or use
`.venv/bin/python`). This creates temporary SQLite stores and generated issuer
keys. The fixture compares a v1 free-text rice objective with a separately
signed v2 structured product scope. It uses fixed clear risk and automatically
granted local principal fixture approval. Its provider is an isolated local
simulator; it neither measures ML accuracy nor observed human consent.

To retain a run, pass `--output PATH`. The command refuses to overwrite an
existing file. The Phase 7A recorded development result is under
`razorbench/results/structured_intent_dev_v1/`.

