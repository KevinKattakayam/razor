from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pydantic import ValidationError

from authorization import AuthorizationRegistry, IntentContract, ProposedAction, SignedContract, parse_json_strict, sign_contract

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def contract(**changes):
    fields = dict(schema_version='razor-intent-v1', contract_id='c1', revision=1,
                  issuer_id='issuer', key_id='key', tenant_id='tenant', principal_id='person',
                  agent_id='agent', audience='razor', issued_at=NOW-timedelta(minutes=1),
                  not_before=NOW-timedelta(minutes=1), expires_at=NOW+timedelta(days=1),
                  currency='INR', max_amount_minor=10000, max_cumulative_minor=100000,
                  allowed_actions=('payment',), allowed_merchants=('merchant',),
                  allowed_beneficiaries=('payee',), allowed_categories=('grocery',),
                  objective='Buy groceries')
    fields.update(changes)
    return IntentContract.model_validate(fields)


def action(**changes):
    fields = dict(contract_id='c1', revision=1, tenant_id='tenant', principal_id='person',
                  agent_id='agent', audience='razor', action='payment', currency='INR',
                  amount_minor=1000, merchant_id='merchant', beneficiary_id='payee',
                  categories=('grocery',))
    fields.update(changes)
    return ProposedAction.model_validate(fields)


@pytest.fixture
def provisioned(tmp_path):
    private = Ed25519PrivateKey.generate()
    registry = AuthorizationRegistry(tmp_path / 'authorization.sqlite', clock=lambda: NOW)
    public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    registry.provision_key(tenant='tenant', issuer='issuer', key_id='key', public_key=public,
                           valid_from=NOW-timedelta(days=1), valid_until=NOW+timedelta(days=3))
    return registry, private


@pytest.mark.parametrize('changes', [
    {'max_amount_minor': 1.0}, {'max_amount_minor': True}, {'max_amount_minor': -1},
    {'max_amount_minor': 10**13}, {'currency': 'USD'}, {'allowed_merchants': ()},
    {'allowed_merchants': ('*',)}, {'prohibited_categories': ('grocery',)},
    {'prohibited_actions': ('payment',)}, {'expires_at': NOW+timedelta(days=400)},
    {'expires_at': NOW-timedelta(days=2)}, {'schema_version': 'v2'},
    {'not_before': NOW+timedelta(days=2)}, {'unknown': 'authority'},
])
def test_contract_rejects_unsafe_values(changes):
    with pytest.raises(ValidationError):
        contract(**changes)


@pytest.mark.parametrize('changes', [{'amount_minor': True}, {'amount_minor': 1.5},
                                     {'amount_minor': -1}, {'currency': 'USD'},
                                     {'categories': ()}, {'action': 'refund'}])
def test_action_rejects_unsafe_values(changes):
    with pytest.raises(ValidationError):
        action(**changes)


def test_strict_json_rejects_duplicates_and_nonfinite():
    for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b'[]', b'x'*20000):
        with pytest.raises((ValueError, UnicodeDecodeError)):
            parse_json_strict(raw)


def test_valid_registration_scope_and_no_execution(provisioned):
    registry, private = provisioned
    signed = sign_contract(contract(), private)
    assert registry.register(signed) == signed.contract.digest()
    assert registry.register(signed) == signed.contract.digest()
    evidence = registry.verify_action(action())
    assert evidence['signature_verified'] and evidence['lifecycle_verified']
    assert evidence['identity_verified'] and evidence['scope_verified']
    assert evidence['authorization_verified']
    assert evidence['execution_authorized'] is False
    assert evidence['cumulative_enforcement'] == 'unresolved_no_spending_ledger'
    assert evidence['transaction_fact_trust'] == 'caller_supplied_unverified'


@pytest.mark.parametrize('changed', [
    {'max_amount_minor': 20000}, {'principal_id': 'other'}, {'agent_id': 'other'},
    {'tenant_id': 'other'}, {'audience': 'other'}, {'issuer_id': 'other'}, {'key_id': 'other'},
])
def test_signed_modification_rejected(provisioned, changed):
    registry, private = provisioned
    signed = sign_contract(contract(), private)
    tampered = SignedContract.model_validate({**signed.model_dump(),
                                               'contract': signed.contract.model_copy(update=changed)})
    with pytest.raises(ValueError):
        registry.register(tampered)


def test_unknown_key_and_caller_public_key_are_not_trust(provisioned):
    registry, private = provisioned
    rogue = Ed25519PrivateKey.generate()
    signed = sign_contract(contract(), rogue)
    with pytest.raises(ValueError):
        registry.register(signed)
    with pytest.raises(ValidationError):
        SignedContract.model_validate({**signed.model_dump(), 'public_key': 'caller-key'})
    with pytest.raises(ValueError):
        registry.register(sign_contract(contract(key_id='unknown'), private))
    with pytest.raises(ValidationError):
        SignedContract.model_validate({**signed.model_dump(), 'algorithm': 'none'})


@pytest.mark.parametrize('changed,failed', [
    ({'agent_id': 'other'}, 'agent_id'), ({'principal_id': 'other'}, 'principal_id'),
    ({'audience': 'other'}, 'audience'), ({'merchant_id': 'other'}, 'merchant'),
    ({'beneficiary_id': 'other'}, 'beneficiary'), ({'categories': ('luxury',)}, 'category'),
    ({'amount_minor': 10001}, 'amount'),
])
def test_scope_restrictions(provisioned, changed, failed):
    registry, private = provisioned
    registry.register(sign_contract(contract(), private))
    result = registry.verify_action(action(**changed))
    assert failed in result['failed_constraints']
    assert not result['authorization_verified'] and not result['execution_authorized']


def test_lifecycle_persists_and_revisions(provisioned):
    registry, private = provisioned
    registry.register(sign_contract(contract(), private))
    registry.transition(tenant='tenant', contract_id='c1', revision=1, state='suspended')
    assert not registry.verify_action(action())['authorization_verified']
    registry.transition(tenant='tenant', contract_id='c1', revision=1, state='active')
    assert registry.verify_action(action())['authorization_verified']
    registry.register(sign_contract(contract(revision=2), private))
    assert not registry.verify_action(action())['authorization_verified']
    assert registry.verify_action(action(revision=2))['authorization_verified']
    registry.transition(tenant='tenant', contract_id='c1', revision=2, state='revoked')
    restarted = AuthorizationRegistry(registry.path, clock=lambda: NOW)
    assert not restarted.verify_action(action(revision=2))['authorization_verified']
    with pytest.raises(ValueError):
        restarted.transition(tenant='tenant', contract_id='c1', revision=2, state='active')
    with pytest.raises(ValueError):
        restarted.register(sign_contract(contract(revision=1, objective='different'), private))
    with pytest.raises(ValueError):
        restarted.register(sign_contract(contract(revision=4), private))


def test_key_revocation_and_time(provisioned):
    registry, private = provisioned
    signed = sign_contract(contract(), private)
    registry.register(signed)
    assert not registry.verify_action(action(), at=NOW+timedelta(days=2))['authorization_verified']
    assert not registry.verify_action(action(), at=NOW-timedelta(days=1))['authorization_verified']
    registry.set_key_state(tenant='tenant', issuer='issuer', key_id='key', revoke=True)
    assert not registry.verify_action(action())['authorization_verified']
    with pytest.raises(ValueError):
        registry.set_key_state(tenant='tenant', issuer='issuer', key_id='key', active=True)


def test_tenant_isolation(provisioned):
    registry, private = provisioned
    registry.register(sign_contract(contract(), private))
    assert registry.lookup(tenant='other', contract_id='c1', revision=1) is None
    assert not registry.verify_action(action(tenant_id='other'))['authorization_verified']
    with pytest.raises(ValueError):
        registry.transition(tenant='other', contract_id='c1', revision=1, state='revoked')


def test_envelope_json_duplicate_and_untrusted_key(provisioned):
    registry, private = provisioned
    signed = sign_contract(contract(), private)
    raw = signed.model_dump_json()
    assert SignedContract.from_json(raw) == signed
    with pytest.raises(ValueError, match='duplicate'):
        SignedContract.from_json(raw[:-1] + ',"algorithm":"Ed25519"}')
    with pytest.raises(ValidationError):
        SignedContract.from_json(raw[:-1] + ',"public_key":"untrusted"}')
    registry.register(SignedContract.from_json(raw))


def test_cross_issuer_and_tenant_key_substitution(provisioned):
    registry, private = provisioned
    public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    registry.provision_key(tenant='other', issuer='issuer', key_id='key', public_key=public,
                           valid_from=NOW-timedelta(days=1), valid_until=NOW+timedelta(days=3))
    for altered in (contract(tenant_id='other', issuer_id='different'),
                    contract(tenant_id='tenant', issuer_id='different')):
        with pytest.raises(ValueError):
            registry.register(sign_contract(altered, private))


def test_pipeline_verified_contract_is_still_diagnostic(provisioned, tmp_path, monkeypatch):
    from unittest.mock import Mock
    import pipeline
    from layer2_detector.features import FEATURE_COLUMNS
    from layer2_detector.model import BehavioralRiskResult

    registry, private = provisioned
    registry.register(sign_contract(contract(tenant_id='tenant', allowed_categories=('grocery',)), private))
    monkeypatch.setenv('AUTHORIZATION_DB', str(registry.path))
    registry_class = pipeline.AuthorizationRegistry
    monkeypatch.setattr(pipeline, 'AuthorizationRegistry', lambda path: registry_class(path, clock=lambda: NOW))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pipeline, 'ROOT', tmp_path)
    (tmp_path / 'results').mkdir()
    model = Mock(feature_names=FEATURE_COLUMNS)
    model.score_single.return_value = BehavioralRiskResult(0.01, 'pass', 0.5, [], {})
    monkeypatch.setattr(pipeline.BehavioralRiskModel, 'load', Mock(return_value=model))
    legacy_mandate = {'mandate_id': 'UMN135EA7E049064089', 'amount_ceiling': 100,
                      'amount_rule': 'max', 'permitted_categories': ['grocery'],
                      'time_window_start_hour': 0, 'time_window_end_hour': 24,
                      'lifecycle_state': 'active', 'primary_agent_type': 'agent',
                      'cumulative_spend_limit': 100, 'cadence': 'on_demand',
                      'purpose': 'grocery rice'}
    transaction = {'transaction_id': 'phase2', 'mandate_id': legacy_mandate['mandate_id'],
                   'amount': 10, 'cart_category': 'grocery', 'cart_items': ['rice'],
                   'timestamp': '2025-06-01T10:00:00+05:30', 'agent_type': 'agent',
                   'cumulative_mandate_spend': 10, 'principal_id': 'person', 'agent_id': 'agent',
                   'audience': 'razor', 'action': 'payment', 'currency': 'INR',
                   'amount_minor': 1000, 'merchant_id': 'merchant', 'beneficiary_id': 'payee',
                   'categories': ('grocery',)}
    payload = {'mandate': legacy_mandate, 'transaction': transaction,
               'authorization_reference': {'contract_id': 'c1', 'revision': 1},
               'layer2_features': dict.fromkeys(FEATURE_COLUMNS, 0),
               'execution_authorized': True, 'public_key': 'caller supplied'}
    favorable = pipeline.evaluate_transaction(payload, merchant_id='tenant')
    assert favorable['authorization']['authorization_verified']
    assert favorable['authorization']['transaction_fact_trust'] == 'caller_supplied_unverified'
    assert favorable['decision']['execution_authorized'] is False
    assert favorable['authorization']['cumulative_enforcement'] == 'unresolved_no_spending_ledger'
    transaction['amount_minor'] = 2000
    conflicting = pipeline.evaluate_transaction(payload, merchant_id='tenant')
    assert 'legacy_transaction_mismatch' in conflicting['authorization']['failed_constraints']
    assert conflicting['transaction_disposition'] == 'blocked'
    transaction['amount_minor'] = 1000
    registry.transition(tenant='tenant', contract_id='c1', revision=1, state='revoked')
    restricted = pipeline.evaluate_transaction(payload, merchant_id='tenant')
    assert not restricted['authorization']['authorization_verified']
    assert restricted['transaction_disposition'] == 'blocked'
    assert 'AUTHORIZATION' in restricted['layer1']['failed_checks']
    model.score_single.return_value = BehavioralRiskResult(0.99, 'attack', 0.5, [], {})
    registry.register(sign_contract(contract(revision=2, tenant_id='tenant'), private))
    payload['authorization_reference']['revision'] = 2
    review = pipeline.evaluate_transaction(payload, merchant_id='tenant')
    assert review['authorization']['authorization_verified']
    assert review['transaction_disposition'] == 'pending review'
    assert review['decision']['execution_authorized'] is False
