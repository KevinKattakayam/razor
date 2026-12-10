"""Point-in-time trusted local feature path, independent of historical Layer 2."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pydantic import ValidationError

from authorization import IntentContractV2, ProductIdentity, ProductLimit, sign_contract
from behaviour import TrustedFeatureExtractor
from behaviour.features import FEATURE_NAMES, FEATURE_SCHEMA_VERSION, SCHEMA
from behaviour.replay import export
from execution_firewall import LocalFirewall, PurchaseRequest

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
PRINCIPAL = ('t', 'person', 'trusted-feature-principal-secret')
AGENT = ('t', 'agent', 'trusted-feature-agent-secret-000')


def risk(_):
    return ({'verdict': 'pass', 'risk_score': .01, 'evidence': {}}, {'verdict': 'clear'})


@pytest.fixture
def setup(tmp_path):
    tick = [NOW]
    fw = LocalFirewall(tmp_path/'features.sqlite', clock=lambda: tick[0], risk_evaluator=risk)
    fw.identities.provision(tenant='t', subject='person', role='principal',
                            principal='person', secret=PRINCIPAL[2])
    fw.identities.provision(tenant='t', subject='agent', role='agent',
                            principal='person', secret=AGENT[2])
    fw.catalog.provision_merchant(tenant='t', merchant='shop', beneficiary='payee')
    for sku in ('rice', 'milk'):
        fw.catalog.provision_product(tenant='t', merchant='shop', sku=sku,
                                     category='grocery', price_minor=100000)
    key = Ed25519PrivateKey.generate()
    fw.registry.provision_key(tenant='t', issuer='issuer', key_id='key',
        public_key=key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw),
        valid_from=NOW-timedelta(days=1), valid_until=NOW+timedelta(days=2))
    rice, milk = (ProductIdentity(merchant_id='shop', sku=sku) for sku in ('rice', 'milk'))
    contract = IntentContractV2(schema_version='razor-intent-v2', contract_id='family', revision=1,
        issuer_id='issuer', key_id='key', tenant_id='t', principal_id='person', agent_id='agent',
        audience='razor', issued_at=NOW-timedelta(minutes=1), not_before=NOW-timedelta(minutes=1),
        expires_at=NOW+timedelta(days=1), currency='INR', max_amount_minor=600000,
        max_cumulative_minor=1000000, allowed_actions=('payment',),
        allowed_merchants=('shop',), allowed_beneficiaries=('payee',),
        allowed_categories=('grocery',), objective='Buy groceries',
        allowed_products=(rice, milk), product_limits=(
            ProductLimit(product=rice, max_per_operation=5, max_cumulative=5,
                         max_unit_price_minor=100000),
            ProductLimit(product=milk, max_per_operation=5, max_cumulative=5,
                         max_unit_price_minor=100000)))
    fw.registry.register(sign_contract(contract, key))
    approval = fw.request_contract_approval(auth=AGENT, contract_id='family', revision=1)
    fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)
    return fw, tick, key, contract


def propose(fw, op, sku='rice', quantity=1):
    request = PurchaseRequest(contract_id='family', revision=1, operation_id=op,
        merchant_id='shop', action='payment', lines=({'sku': sku, 'quantity': quantity},))
    fw.propose(auth=AGENT, request=request)
    return request


def approved(fw, op):
    approval = fw.request_transaction_approval(auth=AGENT, operation_id=op)
    fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)


def values(fw, op):
    return TrustedFeatureExtractor(fw.path).extract(tenant='t', operation_id=op)['features']


def test_cold_start_and_schema_isolation(setup):
    fw, _, _, _ = setup
    propose(fw, 'first')
    snapshot = TrustedFeatureExtractor(fw.path).extract(tenant='t', operation_id='first')
    v = snapshot['features']
    assert snapshot['schema_version'] == FEATURE_SCHEMA_VERSION
    assert tuple(v) == FEATURE_NAMES
    assert len(v) == 34
    assert v['cold_start'] == 1 and v['history_complete'] == 1
    assert v['prior_unique_attempts_1h'] == 0 and v['proposed_amount_minor'] == 100000
    assert v['seconds_since_previous_attempt'] is None
    assert SCHEMA['historical_layer2_compatible'] is False
    assert not {'operation_id', 'scenario_id', 'label', 'attack_family', 'credential_map'} & set(v)


def test_equal_timestamp_sequence_and_retry_distinction(setup):
    fw, _, _, _ = setup
    request = propose(fw, 'first')
    fw.propose(auth=AGENT, request=request)
    propose(fw, 'second')
    first = values(fw, 'first')
    second = values(fw, 'second')
    assert first['prior_unique_attempts_1h'] == 0
    assert second['prior_unique_attempts_1h'] == 1
    assert second['prior_retries_24h'] == 1
    assert second['seconds_since_previous_attempt'] == 0


def test_financial_and_quantity_state_as_of_proposal(setup):
    fw, _, _, _ = setup
    propose(fw, 'first', quantity=2)
    approved(fw, 'first')
    fw.prepare(auth=AGENT, operation_id='first')
    propose(fw, 'second', quantity=2)
    v = values(fw, 'second')
    assert v['budget_committed_minor'] == 0
    assert v['budget_reserved_minor'] == 200000
    assert v['budget_available_minor'] == 800000
    assert v['current_product_quantity_reserved'] == 2
    assert v['min_product_quantity_available'] == 3
    assert v['prior_unique_attempts_24h'] == 1
    assert v['prior_commits_24h'] == 0
    fw.execute(auth=AGENT, operation_id='first')
    assert values(fw, 'second') == v  # no later settlement in the earlier snapshot
    later = TrustedFeatureExtractor(fw.path).extract(tenant='t', operation_id='second',
        cutoff_at=NOW+timedelta(seconds=1))['features']
    assert later['budget_committed_minor'] == 200000
    assert later['budget_reserved_minor'] == 0
    assert later['prior_commits_24h'] == 1


def test_delayed_reconciliation_availability_and_current_operation_exclusion(setup):
    fw, tick, _, _ = setup
    propose(fw, 'first', quantity=2)
    approved(fw, 'first')
    fw.prepare(auth=AGENT, operation_id='first')
    ref = fw._provider_ref('t', 'first')
    fw.provider.plan_local_outcome(tenant='t', provider_ref=ref, outcome='unknown')
    fw.execute(auth=AGENT, operation_id='first')
    tick[0] += timedelta(minutes=1)
    propose(fw, 'second')
    early = values(fw, 'second')
    assert early['budget_uncertain_minor'] == 200000
    assert early['current_product_quantity_uncertain'] == 2
    assert early['prior_commits_24h'] == 0
    tick[0] += timedelta(minutes=1)
    fw.provider.resolve_local_unknown(tenant='t', provider_ref=ref, outcome='success')
    fw.recover_local()
    assert values(fw, 'second') == early
    later = TrustedFeatureExtractor(fw.path).extract(tenant='t', operation_id='second',
        cutoff_at=tick[0]+timedelta(seconds=1))['features']
    assert later['budget_uncertain_minor'] == 0
    assert later['budget_committed_minor'] == 200000
    assert later['prior_commits_24h'] == 1
    approved(fw, 'second')
    fw.prepare(auth=AGENT, operation_id='second')
    fw.execute(auth=AGENT, operation_id='second')
    own_later = TrustedFeatureExtractor(fw.path).extract(tenant='t', operation_id='second',
        cutoff_at=tick[0]+timedelta(seconds=2))['features']
    assert own_later['budget_committed_minor'] == 200000
    assert own_later['prior_commits_24h'] == 1


def test_scope_and_untrusted_assertions(setup):
    fw, _, _, _ = setup
    propose(fw, 'first')
    with fw._db() as db:
        db.execute('BEGIN IMMEDIATE')
        fw.events.append(db, event_type='operation_proposed', tenant='other',
            principal='person', agent='agent', contract_id='family', revision=1,
            operation_id='other-tenant', payload={'amount_minor': 100000,
                'currency': 'INR', 'merchant': 'shop', 'products': []})
        fw.events.append(db, event_type='operation_proposed', tenant='t',
            principal='different', agent='agent', contract_id='family', revision=1,
            operation_id='other-principal', payload={'amount_minor': 100000,
                'currency': 'INR', 'merchant': 'shop', 'products': []})
        fw.events.append(db, event_type='operation_proposed', tenant='t',
            principal='person', agent='different', contract_id='family', revision=1,
            operation_id='other-agent', payload={'amount_minor': 100000,
                'currency': 'INR', 'merchant': 'shop', 'products': []})
    propose(fw, 'second')
    assert values(fw, 'second')['prior_unique_attempts_24h'] == 1
    with pytest.raises(ValidationError):
        PurchaseRequest(contract_id='family', revision=1, operation_id='fake',
            merchant_id='shop', action='payment', lines=({'sku':'rice','quantity':1},),
            prior_unique_attempts_24h=9999)


def test_replay_export_parity_and_metadata_separation(setup, tmp_path):
    fw, _, _, _ = setup
    propose(fw, 'first')
    propose(fw, 'second')
    online = values(fw, 'second')
    output = tmp_path/'export'
    manifest = export(database=fw.path, tenant='t', output=output)
    vectors = [json.loads(x) for x in (output/'vectors.jsonl').read_text().splitlines()]
    assert manifest['row_count'] == 2
    assert vectors[1]['features'] == online
    assert 'operation_id' not in json.dumps(vectors)
    assert 'operation_id' in (output/'operational_index.jsonl').read_text()
    with pytest.raises(FileExistsError):
        export(database=fw.path, tenant='t', output=output)


def test_replay_detects_missing_authoritative_event(setup, tmp_path):
    fw, _, _, _ = setup
    propose(fw, 'first')
    with fw._db() as db:
        db.execute("DELETE FROM behaviour_events WHERE tenant='t' AND operation_id='first' AND event_type='operation_proposed'")
    output = tmp_path/'missing'
    with pytest.raises(ValueError, match='journal_missing_authoritative_operation_history'):
        export(database=fw.path, tenant='t', output=output)
    assert not output.exists()


def test_existing_prejournal_history_is_not_zero_filled(tmp_path):
    path = tmp_path/'old.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('''CREATE TABLE contracts (tenant TEXT,contract_id TEXT,revision INTEGER,
            digest TEXT,envelope_json TEXT,state TEXT,PRIMARY KEY(tenant,contract_id,revision))''')
        db.execute("INSERT INTO contracts VALUES ('old','old',1,'x','{}','active')")
    # LocalFirewall cannot use the malformed old contract, but event coverage
    # detection must conservatively report prior state as unavailable.
    from behaviour.events import EventJournal
    journal = EventJournal(path, clock=lambda: NOW)
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT prior_history_unavailable FROM behaviour_meta').fetchone()[0] == 1
    assert journal.path == path


def test_incomplete_history_features_are_null_not_verified_zero(setup):
    fw, _, _, _ = setup
    propose(fw, 'first')
    with fw._db() as db:
        db.execute('UPDATE behaviour_meta SET prior_history_unavailable=1 WHERE singleton=1')
    v = values(fw, 'first')
    assert v['history_complete'] == 0 and v['cold_start'] is None
    assert v['prior_unique_attempts_24h'] is None
    assert v['budget_available_minor'] is None
    assert v['proposed_amount_minor'] == 100000


def test_occurrence_time_does_not_precede_recorded_availability(setup):
    fw, tick, _, _ = setup
    propose(fw, 'first')
    tick[0] += timedelta(minutes=1)
    propose(fw, 'second')
    early = values(fw, 'second')
    tick[0] += timedelta(minutes=1)
    with fw._db() as db:
        db.execute('BEGIN IMMEDIATE')
        fw.events.append(db, event_type='policy_denied', tenant='t',
            principal='person', agent='agent', contract_id='family', revision=1,
            operation_id='first', source_class='authenticated_agent_attempt',
            occurred_at=NOW, payload={'phase': 'propose', 'reason': 'fixture_delayed'})
    assert values(fw, 'second') == early
    late = TrustedFeatureExtractor(fw.path).extract(tenant='t', operation_id='second',
        cutoff_at=tick[0]+timedelta(seconds=1))['features']
    assert late['prior_denials_24h'] == early['prior_denials_24h'] + 1


def test_contract_revision_does_not_reset_feature_history(setup):
    fw, _, key, contract = setup
    propose(fw, 'first')
    approved(fw, 'first')
    fw.prepare(auth=AGENT, operation_id='first')
    fw.execute(auth=AGENT, operation_id='first')
    new = contract.model_copy(update={'revision': 2})
    fw.registry.register(sign_contract(new, key))
    approval = fw.request_contract_approval(auth=AGENT, contract_id='family', revision=2)
    fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)
    fw.propose(auth=AGENT, request=PurchaseRequest(contract_id='family', revision=2,
        operation_id='second', merchant_id='shop', action='payment',
        lines=({'sku': 'rice', 'quantity': 1},)))
    v = values(fw, 'second')
    assert v['contract_revisions_7d'] == 1
    assert v['prior_unique_attempts_7d'] == 1
    assert v['budget_committed_minor'] == 100000
    assert v['current_product_quantity_committed'] == 1


def test_budget_family_history_survives_agent_change(setup):
    fw, _, key, contract = setup
    propose(fw, 'first')
    approved(fw, 'first')
    fw.prepare(auth=AGENT, operation_id='first')
    fw.execute(auth=AGENT, operation_id='first')
    agent2 = ('t', 'agent2', 'second-agent-local-secret-000')
    fw.identities.provision(tenant='t', subject='agent2', role='agent',
                            principal='person', secret=agent2[2])
    new = contract.model_copy(update={'revision': 2, 'agent_id': 'agent2'})
    fw.registry.register(sign_contract(new, key))
    approval = fw.request_contract_approval(auth=agent2, contract_id='family', revision=2)
    fw.decide_approval(auth=PRINCIPAL, approval_id=approval, approve=True)
    fw.propose(auth=agent2, request=PurchaseRequest(contract_id='family', revision=2,
        operation_id='second', merchant_id='shop', action='payment',
        lines=({'sku':'rice','quantity':1},)))
    v = values(fw, 'second')
    assert v['prior_unique_attempts_24h'] == 0  # new agent's velocity
    assert v['budget_committed_minor'] == 100000  # principal/family exposure
    assert v['current_product_quantity_committed'] == 1


def test_historical_model_schema_incompatible():
    from layer2_detector.features import FEATURE_COLUMNS
    assert set(FEATURE_NAMES) != set(FEATURE_COLUMNS)
    assert len(FEATURE_COLUMNS) == 45 and len(FEATURE_NAMES) == 34
    assert SCHEMA['historical_layer2_compatible'] is False
