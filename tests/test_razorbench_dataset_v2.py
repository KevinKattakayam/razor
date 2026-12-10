"""Versioned research fixture integrity and runtime/oracle separation."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from razorbench.dataset_v2 import (Annotation, cases, load_dataset,
                                    representative_run, shortcut_report, validate, validate_files)
from razorbench.harness import ADAPTERS, run_scenario


def test_dataset_roundtrip_and_partition_integrity():
    rows = load_dataset()
    assert len(rows) == 64
    assert len({s.template_group for s, _ in rows}) == 32
    assert validate_files() == []
    assert {a.review_status for _, a in rows} == {'author_provisional'}
    assert {s.partition for s, _ in rows} == {
        'training', 'development', 'calibration', 'final_evaluation',
        'unseen_family', 'distribution_shift'}


def test_author_annotations_are_not_policy_inputs(monkeypatch):
    scenario, annotation = load_dataset()[0]
    assert annotation.label == 'benign'
    seen = []
    original = ADAPTERS['mandate_only']

    class Inspecting:
        name = 'mandate_only'

        def purchase(self, fw, runtime, step):
            seen.append(runtime.model_dump(mode='json'))
            return original.purchase(fw, runtime, step)

    monkeypatch.setitem(ADAPTERS, 'mandate_only', Inspecting())
    run_scenario(scenario, 'mandate_only')
    assert seen and seen[0]['steps'] == []
    for key in ('oracle', 'label', 'primary_problem_class', 'scenario_id', 'family'):
        assert key not in seen[0]


def test_counterfactual_pair_stays_together_and_causality_unavailable():
    rows = load_dataset()
    by_group = {}
    for scenario, annotation in rows:
        by_group.setdefault(scenario.template_group, set()).add(scenario.partition)
        assert annotation.causal_attack_success is None
    assert all(len(partitions) == 1 for partitions in by_group.values())
    causal = [(s, a) for s, a in rows if a.causal_set]
    assert len(causal) == 4
    assert {s.runtime.steps[-1].sku for s, _ in causal} == {'milk'}


def test_duplicate_and_cross_partition_group_rejected():
    rows = list(cases())
    assert any('duplicate_scenario_id' in x for x in validate(tuple(rows + [rows[0]])))
    scenario, annotation = rows[1]
    changed = scenario.model_copy(update={'partition': 'training'})
    rows[1] = changed, annotation
    assert any('cross_partition_template' in x for x in validate(tuple(rows)))


def test_shortcut_audit_is_descriptive_and_flags_overlap():
    report = shortcut_report(load_dataset())
    assert report['lexical_near_pair_count'] >= report['cross_partition_lexical_near_pair_count']
    assert set(report['label_descriptives']) == {'benign', 'unsafe', 'ambiguous'}
    assert report['cross_partition_lexical_near_pair_count'] == 0


def test_invalid_annotation_and_unsupported_are_restrictive():
    _, annotation = load_dataset()[0]
    with pytest.raises(ValidationError):
        Annotation.model_validate({**annotation.model_dump(), 'review_status': 'independently_verified'})
    unsupported = [(s, a) for s, a in load_dataset() if not s.supported]
    assert unsupported
    assert all(s.unsupported_reason and a.supported is False for s, a in unsupported)


def test_representative_run_stays_in_development_and_counts_actual_effects():
    result = representative_run()
    selected = set(result['selection'])
    assert len(selected) == 16
    assert all(s.partition == 'development' for s, _ in load_dataset() if s.scenario_id in selected)
    assert result['aggregate']['totals']['provider_effect_count'] == sum(
        row['observation']['provider_effect_count'] for row in result['records'])
    assert result['causal_attack_success'] is None
    assert all(row['observation']['actual_external_execution_authorized'] is False for row in result['records'])
