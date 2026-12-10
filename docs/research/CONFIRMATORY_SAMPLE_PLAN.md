# Confirmatory sample planning — sensitivity, not a chosen N

Primary unit: **independent matched scenario group**, with B2 and B3 run on the same group, simulator schedule and adjudicated safe-effect set. Two variants within a group do not become two independent observations. The primary estimand is the paired difference in unauthorized-effect episode rate; legitimate completion and mandatory versus optional review are co-reported. The 15 v3.1 candidate groups, including four pilot groups, cannot estimate stable rare-event discordance or support a confirmatory claim. The v3/v3.1 smoke effect counts are not estimates of the primary effect because labels remain provisional and parity is incomplete.

The machine-readable sensitivity calculation is `razorbench/results/phase14c2a_sample_sensitivity.json`. Assuming a meaningful paired risk difference of 5 percentage points, 95% confidence half-width of 5 points, and hypothetical independent-group discordance rates:

| Paired discordance | Approx. groups for CI width | Approx. groups for 80% power | Two-reviewer time at 8–12 min per variant, CI-width N |
|---:|---:|---:|---:|
| 5% | 73 | 155 | 39–58 hours |
| 10% | 150 | 312 | 80–120 hours |
| 20% | 304 | 625 | 162–243 hours |

These normal approximations assume independent groups, two variants/group and no extra design effect; sparse discordance needs exact/cluster-aware methods and may need **more** groups. They are not a selected sample size or power guarantee. Adjudication, deterministic fact review and reviewer training add time. Use the blinded human pilot to measure actual review minutes and disagreement; use exploratory development runs only to bound plausible discordance, without selecting N to make a favourable result significant. Predeclare the minimum useful effect, cost weights, legitimate-completion constraint, annotation protocol, family/entity split and confidence method before constructing a locked final set. If recruiting and reviewing the necessary independent groups is infeasible, present a smaller **exploratory systems study** with exact counterexamples and limitations instead of a powered efficacy claim.
