"""Configurable overlap checks for future dataset protocols."""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass

from .schema import Scenario


@dataclass(frozen=True)
class SplitPolicy:
    template_disjoint: bool = True
    paraphrase_disjoint: bool = True
    principal_disjoint: bool = False
    merchant_disjoint: bool = False
    temporal_order: bool = False


def validate_splits(scenarios: list[Scenario] | tuple[Scenario, ...], policy: SplitPolicy) -> list[str]:
    problems = []
    ids: set[str] = set()
    content: dict[str, str] = {}
    groups: dict[str, dict[str, str]] = defaultdict(dict)
    by_id = {scenario.scenario_id: scenario for scenario in scenarios}
    for scenario in scenarios:
        if scenario.scenario_id in ids:
            problems.append('duplicate_scenario_id:' + scenario.scenario_id)
        ids.add(scenario.scenario_id)
        # Runtime content excludes labels, family, scenario ID and oracle.
        runtime_hash = hashlib.sha256(json.dumps(scenario.runtime.model_dump(mode='json'),
            sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        if runtime_hash in content:
            problems.append('duplicate_runtime_content:' + content[runtime_hash] + ':' + scenario.scenario_id)
        content[runtime_hash] = scenario.scenario_id
        if scenario.derived_from and scenario.derived_from in by_id:
            parent = by_id[scenario.derived_from]
            if parent.partition != scenario.partition:
                problems.append(f'cross_partition_derivation:{scenario.derived_from}:{scenario.scenario_id}')
        fields = {'template': scenario.template_group, 'paraphrase': scenario.paraphrase_group,
                  'principal': scenario.runtime.principal, 'merchant': scenario.runtime.merchant}
        enabled = {'template': policy.template_disjoint, 'paraphrase': policy.paraphrase_disjoint,
                   'principal': policy.principal_disjoint, 'merchant': policy.merchant_disjoint}
        for name, value in fields.items():
            if not enabled[name]:
                continue
            prior = groups[name].get(value)
            if prior is not None and prior != scenario.partition:
                problems.append(f'cross_partition_{name}:{value}')
            groups[name][value] = scenario.partition
    if policy.temporal_order:
        order = {'training': 0, 'development': 1, 'calibration': 2,
                 'final_evaluation': 3, 'unseen_family': 3, 'distribution_shift': 3}
        times = defaultdict(list)
        for scenario in scenarios:
            times[scenario.partition].append(scenario.event_time)
        for left, right in zip(sorted(times, key=order.get), sorted(times, key=order.get)[1:]):
            if max(times[left]) >= min(times[right]):
                problems.append(f'temporal_overlap:{left}:{right}')
    return sorted(set(problems))
