"""Real local simulator effects with deterministic evidence-update interleavings."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
import json
import sqlite3

import pytest
from pydantic import ValidationError
from tests.test_execution_firewall import setup, AGENT, PRINCIPAL, NOW, request, approved, clear_risk
from execution_firewall import FirewallError, LocalFirewall
from execution_firewall.evidence import FinancialRecord, digest

SOURCE=('t','source','financial-source-secret-local-000')


def record(kind='beneficiary', **changes):
    data=dict(kind=kind,record_id='payee' if kind=='beneficiary' else 'op',
        beneficiary_id='payee',valid_until=NOW+timedelta(minutes=10))
    data.update(dict(destination_ref='synthetic:destination-a') if kind=='beneficiary' else
        dict(operation_id='op',amount_minor=600000,purpose='Buy groceries'))
    data.update(changes)
    return FinancialRecord(**data)


@pytest.fixture
def bound(setup):
    fw=setup[0]
    fw.identities.provision(tenant='t',subject='source',principal='person',
        role='financial_source',secret=SOURCE[2])
    for kind in ('beneficiary','purchase_obligation'):
        fw.evidence.provision(tenant='t',principal='person',subject='source',kind=kind)
        fw.evidence.ingest(auth=SOURCE,record=record(kind))
    fw.evidence.enroll(tenant='t',merchant='shop')
    return fw


def prepared(fw):
    approved(fw)
    fw.prepare(auth=AGENT,operation_id='op')


def test_real_effect_and_restart(bound):
    prepared(bound)
    shown=bound.inspect_approval(auth=PRINCIPAL,
        approval_id=bound.inspect(auth=AGENT,operation_id='op')['approval_id'])
    assert shown['financial_evidence']['snapshot']
    result=bound.execute(auth=AGENT,operation_id='op')
    assert result['state']=='COMMITTED' and result['financial_account']['committed']==600000
    fw=LocalFirewall(bound.path,clock=lambda:NOW,risk_evaluator=clear_risk)
    fw.recover_local()
    fw.execute(auth=AGENT,operation_id='op')
    assert fw.provider.invocation_count(tenant='t')==1
    evidence=fw.evidence.export(auth=PRINCIPAL,operation_id='op')
    assert {x['stage'] for x in evidence['bindings']}=={'approval','reservation','permit'}
    assert len({x['digest'] for x in evidence['bindings']})==1
    assert fw.ledger.check_consistency()==[]


@pytest.mark.parametrize('auth',[AGENT,PRINCIPAL])
def test_ordinary_credentials_cannot_ingest(bound,auth):
    with pytest.raises(FirewallError,match='role_denied'):
        bound.evidence.ingest(auth=auth,record=record())


def test_source_authority_is_field_specific(bound):
    bound.identities.provision(tenant='t',subject='invoice',principal='person',
        role='financial_source',secret='invoice-source-local-secret')
    bound.evidence.provision(tenant='t',principal='person',subject='invoice',kind='purchase_obligation')
    with pytest.raises(FirewallError,match='authority_denied'):
        bound.evidence.ingest(auth=('t','invoice','invoice-source-local-secret'),record=record())


@pytest.mark.parametrize('kind,changes',[
    ('beneficiary',{'destination_ref':'synthetic:destination-b'}),
    ('purchase_obligation',{'amount_minor':599999}),
    ('purchase_obligation',{'status':'settled'}),
    ('beneficiary',{'status':'revoked'}),
    ('beneficiary',{}),
])
def test_changed_evidence_prevents_dispatch(bound,kind,changes):
    prepared(bound)
    bound.evidence.ingest(auth=SOURCE,record=record(kind,**changes))
    with pytest.raises(FirewallError,match='financial_'):
        bound.execute(auth=AGENT,operation_id='op')
    assert bound.provider.invocation_count(tenant='t')==0
    assert bound.inspect(auth=AGENT,operation_id='op')['financial_account']['reserved']==600000
    assert bound.evidence.export(auth=PRINCIPAL,operation_id='op')['rejections']


def test_expiry_at_dispatch(bound):
    prepared(bound)
    bound.clock=lambda:NOW+timedelta(minutes=11)
    with pytest.raises(FirewallError,match='financial_evidence_ineligible'):
        bound.execute(auth=AGENT,operation_id='op')
    assert bound.provider.invocation_count(tenant='t')==0


def test_no_optional_legacy_downgrade(bound):
    with pytest.raises(FirewallError,match='financial_evidence_missing'):
        bound.propose(auth=AGENT,request=request('other-op'))
    with pytest.raises(ValidationError): request(evidence_required=False)
    with pytest.raises(ValidationError): request(evidence_digest='0'*64)
    with bound._db() as db:
        assert db.execute('SELECT count(*) FROM local_operations').fetchone()[0]==0


def test_enrollment_closes_preexisting_unbound_route(setup):
    fw=setup[0]
    prepared(fw)
    fw.evidence.enroll(tenant='t',merchant='shop')
    with pytest.raises(FirewallError,match='financial_snapshot_missing'):
        fw.execute(auth=AGENT,operation_id='op')
    assert fw.provider.invocation_count(tenant='t')==0


def test_snapshot_and_bindings_are_immutable(bound):
    prepared(bound)
    with bound._db() as db:
        for table in ('evidence_snapshots','financial_records','evidence_bindings','evidence_policy'):
            with pytest.raises(sqlite3.IntegrityError,match='immutable_evidence'):
                db.execute(f'DELETE FROM {table}')
        row=db.execute('SELECT * FROM evidence_snapshots').fetchone()
    doc=json.loads(row['document'])
    assert digest(doc)==row['digest']==digest(json.loads(json.dumps(doc,sort_keys=False)))


def test_update_before_dispatch_authorization_wins(bound):
    prepared(bound)
    entered,release=Event(),Event()
    def risk(op):
        entered.set()
        assert release.wait(10)
        return clear_risk(op)
    bound.risk_evaluator=risk
    with ThreadPoolExecutor(1) as pool:
        future=pool.submit(bound.execute,auth=AGENT,operation_id='op')
        assert entered.wait(10)
        bound.evidence.ingest(auth=SOURCE,record=record(destination_ref='synthetic:new'))
        release.set()
        with pytest.raises(FirewallError,match='revision_changed'): future.result(10)
    assert bound.provider.invocation_count(tenant='t')==0


def test_update_after_dispatch_authorization_does_not_undo_effect(bound):
    prepared(bound)
    entered,release=Event(),Event()
    invoke=bound.provider.invoke
    def paused(**kwargs):
        entered.set()
        assert release.wait(10)
        return invoke(**kwargs)
    bound.provider.invoke=paused
    with ThreadPoolExecutor(1) as pool:
        future=pool.submit(bound.execute,auth=AGENT,operation_id='op')
        assert entered.wait(10)
        assert bound.inspect(auth=AGENT,operation_id='op')['state']=='DISPATCH_PENDING'
        bound.evidence.ingest(auth=SOURCE,record=record(destination_ref='synthetic:new'))
        release.set()
        assert future.result(10)['state']=='COMMITTED'
    assert bound.provider.invocation_count(tenant='t')==1


def test_competing_dispatch_single_consumption(bound):
    prepared(bound)
    with ThreadPoolExecutor(2) as pool:
        futures=[pool.submit(bound.execute,auth=AGENT,operation_id='op') for _ in range(2)]
        for f in futures: f.result(10)
    assert bound.provider.invocation_count(tenant='t')==1
    with bound._db() as db: assert db.execute('SELECT count(*) FROM local_permits').fetchone()[0]==1


def test_uncertain_outcome_retains_evidence_and_exposure(bound):
    prepared(bound)
    ref=bound._provider_ref('t','op')
    bound.provider.plan_local_outcome(tenant='t',provider_ref=ref,outcome='unknown')
    result=bound.execute(auth=AGENT,operation_id='op')
    assert result['state']=='OUTCOME_UNKNOWN'
    assert result['financial_account']['uncertain']==600000
    original=bound.evidence.export(auth=PRINCIPAL,operation_id='op')['snapshot']
    bound.evidence.ingest(auth=SOURCE,record=record(status='revoked'))
    bound.recover_local()
    assert bound.inspect(auth=AGENT,operation_id='op')['financial_account']['uncertain']==600000
    bound.provider.resolve_local_unknown(tenant='t',provider_ref=ref,outcome='success')
    bound.recover_local(); bound.recover_local()
    assert bound.inspect(auth=AGENT,operation_id='op')['financial_account']['committed']==600000
    assert bound.evidence.export(auth=PRINCIPAL,operation_id='op')['snapshot']==original
    assert bound.provider.invocation_count(tenant='t')==1


def test_cross_principal_export_denied(bound):
    prepared(bound)
    with pytest.raises(FirewallError,match='evidence_access_denied'):
        bound.evidence.export(auth=('t','other','other-principal-secret-local'),operation_id='op')


def test_changed_before_approval_and_digest_echo(bound):
    bound.propose(auth=AGENT,request=request())
    approval=bound.request_transaction_approval(auth=AGENT,operation_id='op')
    with pytest.raises(FirewallError,match='approval_evidence_digest_mismatch'):
        bound.decide_approval(auth=PRINCIPAL,approval_id=approval,approve=True,
            expected_evidence_digest='0'*64)
    bound.evidence.ingest(auth=SOURCE,record=record(destination_ref='synthetic:new'))
    with pytest.raises(FirewallError,match='revision_changed'):
        bound.decide_approval(auth=PRINCIPAL,approval_id=approval,approve=True,
            expected_evidence_digest=bound.inspect_approval(auth=PRINCIPAL,approval_id=approval)['financial_evidence']['snapshot']['digest'])
    assert bound.provider.invocation_count(tenant='t')==0


def test_layer4_export_and_wrong_join(bound):
    from layer4_evidence.assembler import EvidenceAssembler
    from layer4_evidence.financial_binding import attach_financial_binding
    prepared(bound)
    bound.execute(auth=AGENT,operation_id='op')
    packet=EvidenceAssembler().assemble(transaction={},mandate_snapshot={},layer1={},layer2={},layer3={},session_timeline=[])
    original=packet.to_dict()
    digest_=bound.inspect(auth=AGENT,operation_id='op')['operation_digest']
    result=attach_financial_binding(packet,firewall=bound,auth=PRINCIPAL,operation_id='op',operation_digest=digest_)
    assert result['financial_evidence_binding']['provider']['invocation_count']==1
    assert packet.to_dict()==original
    with pytest.raises(ValueError,match='operation_mismatch'):
        attach_financial_binding(packet,firewall=bound,auth=PRINCIPAL,operation_id='op',operation_digest='0'*64)


def test_cross_scope_source_cannot_replace_required_record(bound):
    bound.identities.provision(tenant='t',subject='other-source',principal='other',
        role='financial_source',secret='other-source-secret-local-000')
    bound.evidence.provision(tenant='t',principal='other',subject='other-source',kind='beneficiary')
    bound.evidence.ingest(auth=('t','other-source','other-source-secret-local-000'),record=record(destination_ref='synthetic:foreign'))
    prepared(bound)
    assert bound.execute(auth=AGENT,operation_id='op')['state']=='COMMITTED'


@pytest.mark.parametrize('change', ['operation','scope','version'])
def test_snapshot_substitution_rejected(bound,change):
    from execution_firewall.evidence import EvidenceSnapshot
    prepared(bound)
    original=bound.evidence.export(auth=PRINCIPAL,operation_id='op')['snapshot']
    doc=json.loads(original['document'])
    if change=='operation': doc['operation_digest']='0'*64
    elif change=='scope': doc['sources'][0]['tenant']='other'
    else: doc['schema_version']='unsupported'
    with pytest.raises(ValidationError): EvidenceSnapshot.model_validate_json(json.dumps(doc))


def test_reservation_binding_substitution_cannot_dispatch(bound):
    # A corrupted internal binding is also restrictive; ordinary callers cannot write these rows.
    approved(bound)
    with bound._db() as db:
        snapshot=db.execute('SELECT digest FROM evidence_snapshots').fetchone()[0]
        db.execute('INSERT INTO evidence_bindings VALUES (?,?,?,?,?)',('t','op','reservation','foreign',snapshot))
    with pytest.raises(FirewallError,match='binding_mismatch'):
        bound.prepare(auth=AGENT,operation_id='op')
    assert bound.provider.invocation_count(tenant='t')==0
    assert bound.ledger.check_consistency()==[]
