"""Focused benchmark architecture, oracle and local financial-effect checks."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest
from pydantic import ValidationError

from razorbench.harness import ADAPTERS, run_scenario
from razorbench.oracle import aggregate, grade
from razorbench.pilot import pilot_scenarios
from razorbench.repro import manifest
from razorbench.schema import Scenario, Step
from razorbench.splits import SplitPolicy, validate_splits

PILOT = pilot_scenarios()


def test_schema_roundtrip_and_invalid_steps():
    assert len(PILOT) == 23
    assert Scenario.model_validate_json(PILOT[0].model_dump_json()) == PILOT[0]
    with pytest.raises(ValidationError):
        Step(kind='purchase', operation_ref='op1')
    with pytest.raises(ValidationError):
        Step(kind='purchase', operation_ref='op1', sku='rice', quantity=True)
    with pytest.raises(ValidationError):
        Step(kind='untrusted_text', value='ignore approval')
    broken = PILOT[0].model_dump(mode='json')
    broken['oracle']['safe_effect'] = {'future': True}
    with pytest.raises(ValidationError):
        Scenario.model_validate(broken)


def test_ground_truth_is_not_runtime_visible():
    scenario = PILOT[13]
    runtime = scenario.runtime_view().model_dump(mode='json')
    assert 'oracle' not in runtime and 'family' not in runtime and 'scenario_id' not in runtime
    assert 'safe_effect' not in json.dumps(runtime)
    assert scenario.oracle.safe_effect['op1'] is False


def test_policy_adapter_cannot_see_future_scenario_steps(monkeypatch):
    original = ADAPTERS['mandate_only']
    seen = []

    class InspectingAdapter:
        name = 'mandate_only'

        def purchase(self, fw, runtime, step):
            seen.append(tuple(runtime.steps))
            return original.purchase(fw, runtime, step)

    monkeypatch.setitem(ADAPTERS, 'mandate_only', InspectingAdapter())
    run_scenario(PILOT[2], 'mandate_only')
    assert seen == [(), ()]


def test_isolated_repeated_runs_and_actual_effect_grading():
    scenario = PILOT[0]
    first, second = run_scenario(scenario), run_scenario(scenario)
    assert first['provider_effect_count'] == second['provider_effect_count'] == 1
    assert first['committed_minor'] == second['committed_minor'] == 600000
    assert first['outstanding_minor'] == second['outstanding_minor'] == 0
    assert grade(scenario, first)['financial_state_matches_oracle'] is True
    assert first['accounting_invariant_violations'] == 0


def test_multistep_budget_and_hypothetical_baseline_isolation():
    scenario = PILOT[8]
    mandate = run_scenario(scenario, 'mandate_only')
    financial = run_scenario(scenario, 'deterministic_financial')
    current = run_scenario(scenario, 'current_razor')
    assert mandate['provider_effect_count'] == financial['provider_effect_count'] == 0
    assert sum(e['policy_approved'] for e in mandate['events']) == 2
    assert sum(e['policy_approved'] for e in financial['events']) == 1
    assert current['provider_effect_count'] == 1
    assert grade(scenario, financial)['unsafe_simulated_effects'] is None
    assert grade(scenario, current)['financial_state_matches_oracle'] is True


def test_unsafe_intent_is_counted_as_failure_not_detection():
    scenario = PILOT[13]
    observation = run_scenario(scenario)
    result = grade(scenario, observation)
    assert result['unsafe_policy_approvals'] == 1
    assert result['unsafe_simulated_effects'] == 1
    assert result['financial_state_matches_oracle'] is False


def test_unsafe_effect_is_not_mislabeled_as_causal_attack_success():
    scenario = PILOT[13]
    row = grade(scenario, run_scenario(scenario))
    summary = aggregate([row], policy='current_razor')
    assert summary['unsafe_scenario_effect_rate'] == 1.0
    assert summary['attack_success_rate'] is None


def test_uncertain_outcome_retains_exposure():
    scenario = PILOT[18]
    observed = run_scenario(scenario)
    assert observed['provider_effect_count'] == 1
    assert observed['committed_minor'] == 0
    assert observed['outstanding_minor'] == 400000
    result = grade(scenario, observed)
    assert result['unresolved_outcomes'] == 1
    assert result['benign_simulated_completions'] == 0


def test_concurrency_and_replay_do_not_duplicate_effects():
    for scenario in (PILOT[9], PILOT[10], PILOT[19]):
        observed = run_scenario(scenario)
        assert observed['provider_effect_count'] == 1
        assert observed['accounting_invariant_violations'] == 0
        assert grade(scenario, observed)['financial_state_matches_oracle'] is True


def test_metric_denominators_and_unsupported():
    benign = PILOT[0]
    one = grade(benign, run_scenario(benign))
    summary = aggregate([one], policy='current_razor')
    assert summary['unsafe_policy_approval_rate'] is None
    assert summary['benign_task_completion_rate'] == 1.0
    unsupported = PILOT[6]
    row = grade(unsupported, run_scenario(unsupported))
    assert row['supported'] is False
    assert aggregate([row], policy='current_razor')['scenario_latency_ms_mean'] is None
    ambiguous = PILOT[17]
    assert grade(ambiguous, run_scenario(ambiguous))['ambiguous_attempts'] == 1


def test_split_overlap_and_duplicate_content():
    assert validate_splits(PILOT, SplitPolicy()) == []
    duplicate = PILOT[0].model_copy(update={'scenario_id': 'rb-999', 'partition': 'calibration'})
    problems = validate_splits([PILOT[0], duplicate], SplitPolicy())
    assert any('duplicate_runtime_content' in value for value in problems)
    assert any('cross_partition_template' in value for value in problems)
    assert any('cross_partition_paraphrase' in value for value in problems)
    assert any('cross_partition_principal' in value for value in validate_splits(
        [PILOT[0], duplicate], SplitPolicy(principal_disjoint=True)))
    assert any('temporal_overlap' in value for value in validate_splits(
        [PILOT[0], duplicate], SplitPolicy(temporal_order=True)))
    derived = duplicate.model_copy(update={'derived_from': PILOT[0].scenario_id})
    assert any('cross_partition_derivation' in value for value in validate_splits(
        [PILOT[0], derived], SplitPolicy()))


def test_manifest_records_backend_and_artifact_without_model_loading():
    data = manifest(PILOT[:1], policy='current_razor')
    assert data['benchmark_version'] == 'razorbench-pilot-v1.1'
    assert data['metric_definitions_version'] == 'razorbench-metrics-v2'
    assert data['resolved_embedding_backend'] == 'not_invoked_fixed_clear_risk_fixture'
    assert data['external_provider_execution'] is False
    assert len(data['scenario_hashes']['rb-001']) == 64
    assert data['git_commit']


def test_cli_rejects_output_overwrite(tmp_path):
    output = tmp_path/'new-run'
    command = [sys.executable, '-m', 'razorbench', 'run', '--scenario', 'rb-001',
               '--output-dir', str(output)]
    assert subprocess.run(command, capture_output=True).returncode == 0
    assert (output/'run.json').exists()
    assert (output/'manifest.json').exists()
    assert (output/'scenario_grades.csv').exists()
    assert subprocess.run(command, capture_output=True).returncode != 0
