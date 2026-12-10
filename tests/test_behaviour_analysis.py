"""Exploratory analysis must remain explanatory, temporal and read-only."""
import hashlib
import json
import sqlite3
from datetime import datetime, timezone

import pytest

from behaviour.analysis import AnalysisConfig, analyze_operation, validate_snapshot
from behaviour.cli import run_development
from behaviour.events import EventJournal
from behaviour.features import TrustedFeatureExtractor
from behaviour.quality import assess, load_vectors
from scripts.demo_structured_intent_v2 import run as run_v2

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.fixture(scope='module')
def development(tmp_path_factory):
    output = tmp_path_factory.mktemp('analysis')/'development'
    summary = run_development(output)
    analyses = json.loads((output/'analyses.json').read_text())
    return output, summary, {x['development_operation_ref']:x for x in analyses}


def _journal_fixture(path, amounts, *, other_currency=False):
    journal = EventJournal(path, clock=lambda: NOW)
    with sqlite3.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        journal.append(db, event_type='contract_registered', tenant='t', principal='p',
            agent='a', contract_id='family', revision=1,
            payload={'schema_version':'razor-intent-v1','currency':'INR',
                     'ceiling_minor':1000000,'quantity_limits':[]})
        for i, amount in enumerate(amounts):
            journal.append(db, event_type='operation_proposed', tenant='t', principal='p',
                agent='a', contract_id='family', revision=1, operation_id=f'op-{i}',
                payload={'amount_minor':amount,'currency':'EUR' if other_currency and i==0 else 'INR',
                         'merchant':'shop','products':[{'merchant':'shop','sku':'rice',
                                                        'unit':'each','quantity':1}]})
    return journal


def test_development_methods_are_descriptive_and_reproducible(development):
    _, summary, rows = development
    high = rows['legitimate-high']['analysis']
    assert summary['all_proposal_vector_count'] == 14
    assert high['reference_sample_count'] == 10
    assert high['methods']['median']['state'] == 'available'
    assert high['methods']['mad']['state'] == 'available'
    assert high['universal_anomaly_score'] is None
    assert high['decision_effect'] == 'none_shadow_only'
    assert high['execution_authorized'] is False
    robust = next(o for o in high['observations'] if o['observation_type']=='amount_robust_deviation')
    expected = ((robust['observed_values']['proposed_amount_minor']-
                robust['reference_values']['median_prior_minor']) /
                (1.4826*robust['reference_values']['mad_prior_minor']))
    assert robust['observed_values']['robust_z'] == pytest.approx(expected)
    assert 'fraud' not in robust['explanation'].lower()
    assert rows['legitimate-high']['hard_policy_observation'] == 'proposal_scope_accepted'


def test_pressure_observations_do_not_override_ledger(development):
    _, summary, rows = development
    pressure = rows['pressure']['analysis']
    assert 'quantity_authority_pressure' in summary['pressure_observation_types']
    assert 'uncertain_exposure' in summary['pressure_observation_types']
    assert summary['pressure_prepare_reason'] == 'insufficient_quantity_authority'
    assert summary['local_provider_unique_effects'] == 4
    assert pressure['features']['budget_utilization_ratio'] == 1.0
    assert pressure['features']['min_product_quantity_available'] == 0
    assert pressure['execution_authorized'] is False
    assert summary['external_execution_authorized'] is False


def test_cold_start_and_insufficient_history(development):
    _, _, rows = development
    cold = rows['rice-ok']['analysis']
    assert cold['features']['cold_start'] == 1
    assert cold['methods']['median']['state'] == 'insufficient_history'
    assert cold['methods']['mad']['state'] == 'insufficient_history'
    assert cold['reference_sample_count'] == 0
    assert not any(o['method'] in ('median','mad') for o in cold['observations'])


def test_zero_dispersion_is_explicitly_unsupported(tmp_path):
    path = tmp_path/'zero.sqlite'
    _journal_fixture(path, [100000]*8+[400000])
    result = analyze_operation(path, tenant='t', operation_id='op-8')
    assert result['methods']['median']['state'] == 'available'
    assert result['methods']['mad']['state'] == 'unsupported_zero_dispersion'
    assert not any(o['method']=='mad' for o in result['observations'])


def test_currency_reference_filter_and_same_tenant_principal_agent(tmp_path):
    path = tmp_path/'scope.sqlite'
    journal = _journal_fixture(path, [100000]*8+[400000], other_currency=True)
    with sqlite3.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        for tenant, principal, agent in (('other','p','a'),('t','other','a'),('t','p','other')):
            journal.append(db, event_type='operation_proposed', tenant=tenant,
                principal=principal, agent=agent, contract_id='family', revision=1,
                operation_id=tenant+principal+agent,
                payload={'amount_minor':999999,'currency':'INR','merchant':'other',
                         'products':[]})
        journal.append(db, event_type='operation_proposed', tenant='t', principal='p',
            agent='a', contract_id='family', revision=1, operation_id='op-9',
            payload={'amount_minor':500000,'currency':'INR','merchant':'shop',
                     'products':[{'merchant':'shop','sku':'rice','unit':'each','quantity':1}]})
    result = analyze_operation(path, tenant='t', operation_id='op-9')
    assert result['features']['usable_prior_operations'] == 9
    assert result['reference_sample_count'] == 8  # EUR excluded; other scopes excluded
    assert next(o for o in result['observations'] if o['method']=='median')['reference_values']['median_prior_minor'] == 100000


def test_future_events_and_same_timestamp_sequence_excluded(tmp_path):
    path = tmp_path/'future.sqlite'
    journal = _journal_fixture(path, [100000]*8+[400000])
    before = analyze_operation(path, tenant='t', operation_id='op-8')
    with sqlite3.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        journal.append(db, event_type='operation_proposed', tenant='t', principal='p',
            agent='a', contract_id='family', revision=1, operation_id='later',
            payload={'amount_minor':900000,'currency':'INR','merchant':'shop',
                     'products':[{'merchant':'shop','sku':'rice','unit':'each','quantity':1}]})
    assert analyze_operation(path, tenant='t', operation_id='op-8') == before
    assert analyze_operation(path, tenant='t', operation_id='later')['reference_sample_count'] == 9


def test_missing_and_schema_invalid_fail_closed_for_analysis(tmp_path):
    path = tmp_path/'missing.sqlite'
    _journal_fixture(path,[100000,200000])
    snapshot = TrustedFeatureExtractor(path).extract(tenant='t',operation_id='op-1')
    snapshot['features']['proposed_amount_minor'] = True
    with pytest.raises(ValueError,match='feature_type_invalid'):
        validate_snapshot(snapshot)
    snapshot['features']['proposed_amount_minor'] = 200000
    snapshot['schema_version'] = 'historical-layer2'
    with pytest.raises(ValueError,match='feature_schema_mismatch'):
        validate_snapshot(snapshot)
    with sqlite3.connect(path) as db:
        db.execute('UPDATE behaviour_meta SET prior_history_unavailable=1 WHERE singleton=1')
    unavailable = analyze_operation(path,tenant='t',operation_id='op-1')
    assert unavailable['methods']['median']['state'] == 'unavailable'
    assert unavailable['features']['prior_unique_attempts_24h'] is None
    assert unavailable['reference_sample_count'] == 0


def test_quality_matrix_ranges_missingness_and_small_sample_caveat(development):
    output, _, _ = development
    vectors = load_vectors(output/'feature_export'/'vectors.jsonl')
    report = assess(vectors)
    assert report['feature_count'] == 34 and report['development_vector_count'] == 14
    assert len(report['feature_matrix']) == 34
    by_name = {row['name']:row for row in report['feature_matrix']}
    assert by_name['history_complete']['constant_in_sample']
    assert by_name['proposed_amount_minor']['missing_count'] == 0
    assert by_name['seconds_since_previous_attempt']['missing_count'] == 1
    assert 'tiny_author_visible_local_fixture' in report['limitations']


def test_no_identifiers_or_labels_in_analysis_vector(development):
    output, _, rows = development
    result = rows['pressure']['analysis']
    forbidden = ('scenario_id','attack_family','label','operation_id','credential_map',
                 'oracle','expected_outcome','risk_score')
    for key in forbidden:
        assert key not in result['features']
    vectors = (output/'feature_export'/'vectors.jsonl').read_text()
    for key in forbidden:
        assert key not in vectors
    assert result['analysis_version'] == 'razor-behaviour-analysis-v1'


def test_read_only_analysis_does_not_change_simulator_or_database(tmp_path):
    path = tmp_path/'local.sqlite'
    run_v2(path)
    fw = __import__('execution_firewall').LocalFirewall(path,clock=lambda:NOW)
    before_count = fw.provider.invocation_count(tenant='demo')
    before_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    first = analyze_operation(path,tenant='demo',operation_id='uncertain')
    second = analyze_operation(path,tenant='demo',operation_id='uncertain')
    assert first == second
    assert fw.provider.invocation_count(tenant='demo') == before_count
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before_hash
    assert first['execution_authorized'] is False


def test_unvalidated_config_and_unknown_methods_rejected(tmp_path):
    path = tmp_path/'methods.sqlite'
    _journal_fixture(path,[100000,200000])
    with pytest.raises(ValueError,match='invalid analysis count'):
        AnalysisConfig(min_median_samples=0)
    with pytest.raises(ValueError,match='unsupported_analysis_method'):
        analyze_operation(path,tenant='t',operation_id='op-1',methods=('fraud_probability',))
    baseline = analyze_operation(path,tenant='t',operation_id='op-1',methods=('none',))
    assert baseline['observations'] == [] and baseline['universal_anomaly_score'] is None
