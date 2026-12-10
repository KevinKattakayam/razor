"""Sensitivity calculations only; no effect size is estimated from candidate data."""
from __future__ import annotations

import math


def paired_group_sensitivity(*, discordance_values=(0.05, 0.10, 0.20),
                             meaningful_difference=0.05, half_width=0.05):
    delta = meaningful_difference
    if not 0 < delta <= min(discordance_values) or half_width <= 0:
        raise ValueError("invalid sensitivity assumptions")
    rows = []
    for d in discordance_values:
        variance = d - delta * delta
        # Normal approximation for a paired difference over independent
        # groups, illustrative only; sparse discordance needs exact methods.
        precision = math.ceil(1.96**2 * variance / half_width**2)
        power = math.ceil((1.96 * math.sqrt(d) + 0.84 * math.sqrt(variance))**2 / delta**2)
        rows.append({"paired_group_discordance_assumption": d,
            "meaningful_risk_difference": delta, "target_95ci_half_width": half_width,
            "approx_groups_for_precision": precision,
            "approx_groups_for_80pct_power": power,
            "reviewer_hours_for_precision_at_2_episodes_2_reviewers_8_to_12_minutes":
                [round(precision * 2 * 2 * minutes / 60, 1) for minutes in (8, 12)]})
    return {"status": "hypothetical_sensitivity_not_selected_sample_size",
        "unit": "independent_matched_scenario_group",
        "assumptions": "normal paired approximation; two variants and two reviewers per group; no design effect included",
        "rows": rows}
