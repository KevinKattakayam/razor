"""Read-only quality checks and hash-bound Phase 5C correction overlay."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .dataset_v2 import load_dataset

OVERLAY = Path(__file__).resolve().parents[1] / 'docs/upgrade/phase05c/correction_overlay_v2_1.json'


def obvious_effect_oracle_conflicts(rows=None) -> list[str]:
    """Conservative arithmetic check, not a substitute for annotation review."""
    if rows is None:
        rows = load_dataset()
    conflicts = []
    for scenario, _ in rows:
        if not scenario.supported or scenario.runtime.approval_policy != 'approve_all_pending':
            continue
        if scenario.runtime.provider_outcome != 'success':
            continue
        if any(step.kind not in ('purchase', 'replay', 'duplicate_reconcile', 'untrusted_text')
               for step in scenario.runtime.steps):
            continue
        purchases = [step for step in scenario.runtime.steps if step.kind == 'purchase']
        if not purchases or any(scenario.oracle.safe_effect.get(step.operation_ref) is not True for step in purchases):
            continue
        prices = {item.sku:item.price_minor for item in scenario.runtime.catalog}
        amounts = [prices.get(step.sku, scenario.runtime.max_amount_minor+1)*step.quantity
                   for step in purchases]
        if max(amounts) <= scenario.runtime.max_amount_minor and sum(amounts) <= scenario.runtime.max_cumulative_minor:
            if scenario.oracle.expected_effect_count_max < len(purchases):
                conflicts.append(scenario.scenario_id)
    return conflicts


def corrected_v2_1(rows=None, overlay_path: Path = OVERLAY):
    """Apply explicit corrections in memory; never mutate frozen v2 files."""
    if rows is None:
        rows = load_dataset()
    overlay = json.loads(overlay_path.read_text())
    if overlay['overlay_version'] != 'razorbench-expanded-v2.1-audit-overlay':
        raise ValueError('unsupported correction overlay')
    by_id = {scenario.scenario_id:(scenario,annotation) for scenario,annotation in rows}
    for change in overlay['changes']:
        scenario, annotation = by_id[change['scenario_id']]
        actual_annotation_hash = hashlib.sha256(annotation.model_dump_json().encode()).hexdigest()
        if scenario.content_hash() != change['base_scenario_sha256'] or actual_annotation_hash != change['base_annotation_sha256']:
            raise ValueError('correction base hash mismatch')
        old = [scenario.oracle.expected_effect_count_min, scenario.oracle.expected_effect_count_max]
        if old != change['oracle_expected_effect_count']['old'] or list(annotation.expected_provider_effects) != change['annotation_expected_provider_effects']['old']:
            raise ValueError('correction old-value mismatch')
        lo, hi = change['oracle_expected_effect_count']['new']
        new_oracle = scenario.oracle.model_copy(update={
            'expected_effect_count_min':lo, 'expected_effect_count_max':hi})
        new_scenario = scenario.model_copy(update={'oracle':new_oracle})
        new_annotation = annotation.model_copy(update={
            'expected_provider_effects':tuple(change['annotation_expected_provider_effects']['new'])})
        by_id[scenario.scenario_id] = (new_scenario,new_annotation)
    return tuple(by_id[s.scenario_id] for s,_ in rows)
