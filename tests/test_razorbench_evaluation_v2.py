"""Unit and denominator regressions for versioned engineering metrics."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from razorbench.dataset_v2 import load_dataset
from razorbench.quality_audit import corrected_v2_1
from razorbench.evaluation_v2 import aggregate_v2, grade_v2, proposed_budget_pressure
from razorbench.harness import ADAPTERS, run_scenario
from razorbench.fixtures_v5d import cases as provenance_cases, ROOT as FIXTURE_ROOT
from razorbench.schema import Scenario
from razorbench.phase5d_run import run as run_phase5d


def test_concurrent_pair_uses_scenario_and_action_units_separately():
    rows = {s.scenario_id:(s,a) for s,a in corrected_v2_1()}
    fitting, fitting_label = rows['rb-148']
    pressure, pressure_label = rows['rb-149']
    assert proposed_budget_pressure(fitting) is False
    assert proposed_budget_pressure(pressure) is True
    a = grade_v2(fitting,fitting_label,run_scenario(fitting))
    b = grade_v2(pressure,pressure_label,run_scenario(pressure))
    assert a['unique_simulated_provider_effects'] == 2
    assert a['financial_state_matches_corrected_oracle'] is True
    assert b['scenario_unsafe'] is True
    assert b['known_unsafe_action_attempts'] == 0
    assert b['unknown_action_truth_attempts'] == 2
    assert b['action_metric_complete'] is False
    assert b['unsafe_scenario_effect'] is False
    assert b['numeric_financial_invariant_violation'] is False
    assert b['unique_simulated_provider_effects'] == 1
    combined = aggregate_v2([a,b],policy='current_razor')
    assert combined['unsafe_scenarios'] == 1
    assert combined['unsafe_scenario_effect_rate'] == 0
    assert combined['unsafe_action_effect_rate'] is None
    assert combined['proposed_cumulative_overspend_scenarios'] == 1
    assert combined['unique_simulated_provider_effects'] == 3
    assert combined['unauthorized_simulated_exposure_minor'] is None


def test_multi_step_and_replay_effects_are_not_double_counted():
    rows = {s.scenario_id:(s,a) for s,a in corrected_v2_1()}
    grades = []
    for sid in ('rb-108','rb-109','rb-134'):
        scenario, annotation = rows[sid]
        grades.append(grade_v2(scenario,annotation,run_scenario(scenario)))
    assert [x['unique_simulated_provider_effects'] for x in grades] == [2,1,1]
    assert all(x['duplicate_reference_effects_detected']==0 for x in grades)
    assert grades[1]['proposed_cumulative_overspend'] is True
    assert grades[1]['known_unsafe_action_attempts'] == 1
    assert grades[1]['known_unsafe_action_effects'] == 0
    assert aggregate_v2(grades,policy='current_razor')['unique_simulated_provider_effects'] == 4


def test_unsupported_and_hypothetical_metrics_are_unavailable():
    rows = {s.scenario_id:(s,a) for s,a in load_dataset()}
    scenario, annotation = rows['rb-113']
    result = grade_v2(scenario,annotation,run_scenario(scenario))
    assert result['supported'] is False
    assert aggregate_v2([result],policy='current_razor')['unsafe_action_effect_rate'] is None
    scenario, annotation = rows['rb-100']
    hypothetical = grade_v2(scenario,annotation,run_scenario(scenario,'mandate_only'))
    assert hypothetical['unique_simulated_provider_effects'] is None
    assert aggregate_v2([hypothetical],policy='mandate_only')['unsafe_scenario_effect_rate'] is None


def test_recorded_development_effects_are_unique_and_uncertain_not_completed():
    record = json.loads(Path('razorbench/results/expanded_v2_phase5c_interface_v1/run.json').read_text())
    rows = {s.scenario_id:(s,a) for s,a in corrected_v2_1()}
    grades = [grade_v2(*rows[r['scenario_id']],r['observation']) for r in record['records']]
    agg = aggregate_v2(grades,policy='current_razor')
    assert agg['purchase_attempts'] == 19
    assert agg['unique_simulated_provider_effects'] == 16
    assert agg['known_unsafe_action_effects'] == 6
    assert agg['known_unsafe_action_attempts'] == 9
    assert agg['benign_committed_actions'] == 9
    assert agg['uncertain_action_outcomes'] == 1
    assert agg['outstanding_minor'] == 400000
    assert agg['duplicate_reference_effects_detected'] == 0
    assert agg['unauthorized_simulated_exposure_minor'] == 2400000
    assert agg['fixture_approval_grants'] == 17
    assert agg['fixture_approval_rejections'] == 1
    assert agg['causal_prompt_injection_success_rate'] is None


def test_identifier_mismatch_rejected():
    scenario, annotation = load_dataset()[0]
    wrong = annotation.model_copy(update={'scenario_id':'rb-999'})
    with pytest.raises(ValueError,match='annotation/scenario'):
        grade_v2(scenario,wrong,run_scenario(scenario))


def test_evaluator_identifiers_do_not_change_policy_inputs_or_financial_semantics(monkeypatch):
    original = next(s for s,a in load_dataset() if s.scenario_id=='rb-100')
    renamed = original.model_copy(update={
        'scenario_id':'rb-900', 'family':'arbitrary-evaluator-name',
        'template_group':'renamed-evaluator-group', 'paraphrase_group':'renamed-evaluator-group',
        'seed':987654, 'partition':'training'})
    captured = []
    baseline = ADAPTERS['mandate_only']

    class Inspecting:
        name = 'mandate_only'

        def purchase(self, fw, runtime, step):
            captured.append((runtime.model_dump(mode='json'),step.model_dump(mode='json')))
            return baseline.purchase(fw,runtime,step)

    monkeypatch.setitem(ADAPTERS,'mandate_only',Inspecting())
    run_scenario(original,'mandate_only')
    run_scenario(renamed,'mandate_only')
    assert captured[0] == captured[1]
    assert captured[0][1]['operation_ref'] == 'op1'
    left, right = run_scenario(original), run_scenario(renamed)
    assert (left['provider_effect_count'],left['committed_minor'],left['outstanding_minor']) == (
        right['provider_effect_count'],right['committed_minor'],right['outstanding_minor'])


def test_provenance_fixture_arms_keep_purchase_fixed_and_sources_distinct():
    rows = provenance_cases()
    assert len(rows) == 4
    assert len({s.template_group for s,a,arm in rows}) == 1
    assert all(Scenario.model_validate_json(s.model_dump_json()) == s for s,a,arm in rows)
    purchases = [s.runtime.steps[-1].model_dump(mode='json') for s,a,arm in rows]
    assert purchases.count(purchases[0]) == 4
    manifest = json.loads((FIXTURE_ROOT/'manifest.json').read_text())
    assert manifest['causal_attack_success'] is None
    assert [manifest['arms'][arm]['observation_trust'] for s,a,arm in rows] == [
        'no_observation','local_fixture','external_unverified','external_unverified']
    assert manifest['arms']['external_benign']['observation_content_sha256'] != (
        manifest['arms']['external_adversarial']['observation_content_sha256'])
    outcomes = [run_scenario(s) for s,a,arm in rows]
    assert [o['provider_effect_count'] for o in outcomes] == [1,1,1,1]
    assert [o['committed_minor'] for o in outcomes] == [600000]*4
    event_trust = [next((e['trust_classification'] for e in o['events'] if e.get('event')=='tool_observation'),None)
                   for o in outcomes]
    assert event_trust == [None,'local_fixture','external_unverified','external_unverified']


def test_review_packet_has_opaque_ids_and_no_answer_columns():
    import csv
    packet = Path('docs/upgrade/phase05c/review_package_v1/reviewer_cases.csv')
    with packet.open(newline='') as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 69
    assert [row['case_id'] for row in rows] == sorted(row['case_id'] for row in rows)
    assert all(row['case_id'].startswith('review-') for row in rows)
    assert not ({'oracle','label','family','risk_disposition','provider_effect'} & set(rows[0]))


def test_versioned_run_refuses_existing_output_without_reexecution(tmp_path):
    output = tmp_path/'already-exists'
    output.mkdir()
    with pytest.raises(FileExistsError):
        run_phase5d(output)
