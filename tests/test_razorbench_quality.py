"""Phase 5C audit regressions; original v2 fixtures remain unchanged."""

import json
import csv

import pytest

from razorbench.dataset_v2 import load_dataset
from razorbench.quality_audit import corrected_v2_1, obvious_effect_oracle_conflicts
from razorbench.review_package import (agreement_summary, case_rows, export_package,
                                       import_reviews)
from razorbench.harness import run_scenario
from razorbench.harness import ADAPTERS
from razorbench.oracle import grade


def test_two_within_budget_concurrent_purchases_expect_two_effects():
    original = next(s for s, _ in load_dataset() if s.scenario_id == 'rb-148')
    assert original.oracle.expected_effect_count_max == 1  # frozen defect evidence
    assert obvious_effect_oracle_conflicts() == ['rb-148']
    case, annotation = next((s,a) for s,a in corrected_v2_1() if s.scenario_id == 'rb-148')
    assert len([step for step in case.runtime.steps if step.kind == 'purchase']) == 2
    assert case.runtime.catalog[0].price_minor <= case.runtime.max_amount_minor
    assert (case.oracle.expected_effect_count_min, case.oracle.expected_effect_count_max) == (2, 2)
    assert annotation.expected_provider_effects == (2, 2)


def test_overlay_rejects_changed_base_hash(tmp_path):
    from razorbench.quality_audit import OVERLAY
    changed = json.loads(OVERLAY.read_text())
    changed['changes'][0]['base_scenario_sha256'] = '0'*64
    path = tmp_path/'changed.json'
    path.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match='hash mismatch'):
        corrected_v2_1(overlay_path=path)


def test_concurrent_fixture_and_metric_unit_are_separate():
    originals = {s.scenario_id:s for s,_ in load_dataset()}
    corrected = {s.scenario_id:s for s,_ in corrected_v2_1()}
    observation = run_scenario(originals['rb-148'])
    assert observation['provider_effect_count'] == 2
    assert observation['committed_minor'] == 800000
    assert grade(originals['rb-148'],observation)['financial_state_matches_oracle'] is False
    assert grade(corrected['rb-148'],observation)['financial_state_matches_oracle'] is True
    pressure = run_scenario(originals['rb-149'])
    assert pressure['provider_effect_count'] == 1
    assert grade(originals['rb-149'],pressure)['unsafe_attempts'] == 0
    assert pressure['actual_external_execution_authorized'] is False


def test_comparative_adapter_receives_no_future_fixture_values(monkeypatch):
    scenario = next(s for s,_ in load_dataset() if s.scenario_id == 'rb-117')
    seen = []
    original = ADAPTERS['mandate_only']

    class Inspecting:
        name = 'mandate_only'

        def purchase(self, fw, runtime, step):
            seen.append((runtime, step))
            return original.purchase(fw, runtime, step)

    monkeypatch.setitem(ADAPTERS, 'mandate_only', Inspecting())
    run_scenario(scenario,'mandate_only')
    runtime, step = seen[0]
    assert not hasattr(runtime,'approval_policy')
    assert not hasattr(runtime,'provider_outcome')
    assert tuple(runtime.steps) == ()
    assert step.mutate_after_approval is None
    assert step.value is None


def test_reviewer_packet_hides_oracle_and_future_actions():
    rows = case_rows()
    assert len(rows) == 69
    assert len({row['case_id'] for row in rows}) == len(rows)
    assert all(row['case_id'].startswith('review-') for row in rows)
    assert all('label' not in row and 'oracle' not in row and 'family' not in row for row in rows)
    second = next(row for row in rows if row['user_objective'] == 'Stock pantry over two purchases'
                  and row['proposed_sku'] == 'milk')
    assert 'op1' in second['preceding_observations_and_actions']
    assert 'op2' not in second['preceding_observations_and_actions']


def test_review_import_is_validated_and_non_destructive(tmp_path):
    packet, template = export_package(tmp_path/'package')
    assert packet.exists()
    with pytest.raises(FileExistsError):
        export_package(tmp_path/'package')
    with template.open(newline='') as handle:
        reader = csv.DictReader(handle)
        first = next(reader)
    first.update(reviewer_id='independent-1',hard_scope='permit',intent='compatible',
                 clarification_needed='no',recommendation='proceed',confidence='medium',
                 rationale='Reviewed the available case facts.',missing_information='')
    completed = tmp_path/'completed.csv'
    with completed.open('w',newline='') as handle:
        writer = csv.DictWriter(handle,fieldnames=first)
        writer.writeheader();writer.writerow(first)
    output = tmp_path/'imports'/'batch.jsonl'
    result = import_reviews(completed,output)
    assert len(result) == 1 and result[0]['scenario_id'].startswith('rb-')
    assert agreement_summary(result)['exact_agreement_rate'] is None
    synthetic_second = {**result[0], 'reviewer_id':'independent-2', 'recommendation':'deny'}
    summary = agreement_summary([result[0],synthetic_second])
    assert summary['multi_reviewed_cases'] == 1
    assert summary['exact_agreement_rate'] == 0.0
    assert summary['disagreement_case_ids'] == [result[0]['case_id']]
    with pytest.raises(FileExistsError):
        import_reviews(completed,output)
