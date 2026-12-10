# Controlled lifecycle scheduling — development only

Raw results: `razorbench/results/phase14c2a_controlled_schedules_v2.json`. `razorbench/research_v3/controlled.py` uses a new temporary SQLite database per case, `BEGIN IMMEDIATE` for each state transition, barriers for simultaneous allocation attempts, and events to hold the first writer lock while the competing recovery/dispatch call starts. The local transaction commit is the linearization point. No operational database or provider is contacted.

| Schedule | Actual result | Effect/exposure |
|---|---|---|
| Two 60-unit payments, budget 100 | one `reserved`, one `budget_denied` | 60 reserved; 0 effects |
| Two 100-unit payments, obligation 100 | one `reserved`, one `obligation_denied` | 100 reserved; 0 effects |
| Concurrent permit dispatch for one operation | one `dispatch_authorized`, one `no_new_permit` | one later local effect |
| Recovery writer locks first | `released_undispatched`, then `no_new_permit` | 0 effects, no retained exposure |
| Dispatch writer locks first | `dispatch_authorized`, then `retained_possible_dispatch` | 60 reserved awaiting provider; no release |
| Unknown outcome, then success reconciliation twice | `OUTCOME_UNKNOWN`, `COMMITTED`, `no_change` | 60 uncertain before reconciliation, one effect after |

This is a separate research SQLite state machine, **not** the original in-memory B2/B3 runner or the operational implementation. It validates the proposed ordering and accounting model under the tested schedules; it does not establish cross-instance atomicity or all interleavings. The operational native-invoice concurrency, recovery-versus-dispatch and uncertain-reconciliation regression tests were also run in isolated fixtures (six selected cases passed before the loopback-only HTTP test was retried separately). Post-approval note-only evidence revision is represented in v3/B3; the operational experiment changes a beneficiary destination, so those are **not equivalent**. Reversal has no research transition and remains unsupported. A lost response after an actual effect is not simulated by the main research runner; its `unknown` outcome records no effect. Consequently, provider ambiguity findings must be limited to retained exposure until a verified synthetic reconciliation event.
