# Trusted behavioural feature dictionary — v1

Schema: [schema_v1.json](../../behaviour/schema_v1.json). There are **34 ordered features**. All features are derived from the local server-observed journal; they are shadow data and do not authorize execution. The default decision point is the current operation's recorded `operation_proposed` event. Its server-resolved current facts are available, while historical features use only earlier events and exclude every event belonging to the current operation. Equal timestamps are ordered by the persisted sequence. Historical replay uses the same extractor. Event occurrence time never substitutes for the later recording/availability time.

**Scopes.** Velocity, novelty, approval, denial and completion counts use `(tenant, principal, agent)`. Monetary and quantity authority use `(tenant, principal, stable contract family)`, across agent and contract revisions. Product identity is `(merchant, SKU)` within the tenant; only `each` units and INR are supported. Identifiers are lookup keys and audit metadata, never feature columns. The current proposed amount and product facts come from the local trusted catalog proposal event, not caller-provided statistics. Prior state from a database predating the journal is unknown: history-dependent values are `null`, `history_complete=0`, and `cold_start=null`. A true cold start has complete coverage and zero prior proposals. Ratios without a denominator and time since a nonexistent previous attempt are `null`.

| Feature | Formula and meaning | Unit / source |
| --- | --- | --- |
| `prior_unique_attempts_1h` | Count unique accepted proposals available in prior hour. Retries excluded. | operations / proposal journal |
| `prior_unique_attempts_24h` | Same, prior 24 hours. | operations / proposal journal |
| `prior_unique_attempts_7d` | Same, prior seven days. | operations / proposal journal |
| `prior_retries_24h` | Count separately observed identical proposal retries. Can be caller inflated. | observations / retry journal |
| `prior_denials_24h` | Count distinct operation references with a denial; repeated denial of one reference counts once. An agent can still vary references. | operations / denial journal |
| `prior_commits_24h` | Distinct local simulated operations with a committed reconciliation available in the window. | operations / reconciliation journal |
| `seconds_since_previous_attempt` | Cutoff minus most recent earlier accepted proposal availability time. Equal-time proposals yield zero. | seconds / proposal journal |
| `prior_committed_minor_24h` | Sum family committed reconciliation amounts newly known in the window; not net loss. | INR minor units / reconciliation journal |
| `prior_allocated_minor_24h` | Sum family new reservation allocations in the window, including those later released; activity, not current exposure. | INR minor units / reservation journal |
| `budget_committed_minor` | Family reservations whose latest known state is `COMMITTED`. | INR minor units / reservation state replay |
| `budget_reserved_minor` | Family reservations currently `RESERVED`. | INR minor units / reservation state replay |
| `budget_uncertain_minor` | Family reservations in dispatch-pending, dispatched or unknown state. | INR minor units / reservation state replay |
| `budget_available_minor` | Latest signed family ceiling minus committed, reserved and uncertain obligations. May be negative after a reduced ceiling. | INR minor units / contract and reservation journals |
| `budget_utilization_ratio` | Same obligations divided by latest signed ceiling. This is exposure, not a fraud score. | fraction / contract and reservation journals |
| `proposed_amount_minor` | Exact current server-resolved operation total. | INR minor units / proposal journal |
| `proposed_to_available_ratio` | Proposed total divided by positive available authority. Undefined at zero or negative availability. | fraction / proposal plus family state |
| `proposed_vs_prior_mean_ratio` | Current total divided by mean amount of same-currency prior accepted proposals for this agent. | fraction / proposal journal |
| `merchant_novel` | One if current merchant is absent from the agent's prior proposals, else zero. | Boolean / local catalog proposal journal |
| `product_novel` | One if any current merchant/SKU is absent from prior agent proposals. | Boolean / local catalog proposal journal |
| `distinct_merchants_7d` | Distinct locally resolved merchants in prior seven-day proposals. | count / proposal journal |
| `distinct_products_7d` | Distinct merchant/SKU identities in prior seven-day proposals. | count / proposal journal |
| `repeated_product_attempts_7d` | Prior seven-day proposals containing any current merchant/SKU. | operations / proposal journal |
| `current_product_quantity_committed` | Sum committed `each` quantities for current cart products in the same family. Multiple products are summed as units, not declared equivalent. | each / quantity reservation replay |
| `current_product_quantity_reserved` | Same, currently reserved. | each / quantity reservation replay |
| `current_product_quantity_uncertain` | Same, dispatch/unknown exposure. | each / quantity reservation replay |
| `min_product_quantity_available` | Minimum of signed per-product ceiling minus current obligations across current cart products. `null` for v1 or unsupported product/unit. | each / signed v2 limits and quantity replay |
| `approval_requests_24h` | Agent-scoped contract and transaction approval requests in window. | requests / approval journal |
| `approval_rejections_24h` | Agent-scoped authenticated local principal rejections newly recorded in window. | decisions / approval journal |
| `approval_revocations_24h` | Agent-scoped local principal approval revocations newly recorded in window. | revocations / approval journal |
| `contract_revisions_7d` | New signed revisions greater than one registered in this family in window. Legitimate revision is not attack evidence. | revisions / registry journal |
| `usable_prior_operations` | Prior accepted proposals for this agent with journal coverage. | operations / proposal journal |
| `history_age_seconds` | Cutoff minus first prior accepted proposal availability. `null` without history. | seconds / proposal journal |
| `cold_start` | One for no prior accepted proposal and complete journal coverage, zero otherwise; `null` if older history is unknown. | Boolean / coverage plus proposal journal |
| `history_complete` | One only when the journal began before any persisted operational state in this SQLite database. | Boolean / journal coverage metadata |

All 24-hour and seven-day windows are backward-looking and include prior events with the same timestamp only when their persisted sequence precedes the cutoff. A locally planned provider response is unavailable until reconciliation records it. Risk-model labels, scenario IDs, attack classes, operation IDs, quote digests, approval IDs, credentials and MCP observation contents are absent from the 34-column feature vector. The current legacy Layer 2 model expects a different 45-column synthetic schema; no compatibility adapter or zero padding exists.

**Limits:** the journal starts when upgraded code first opens a database; older records cannot be reconstructed faithfully. External provider timestamps and merchant identity are not independently verified. A privileged process or database operator can alter records. Agent-generated attempts can poison velocity/denial counts despite authenticated observation. The source does not observe hidden agent reasoning or uninstrumented payment paths. The dataset is too small and synthetic for supervised performance claims.
