"""Native invoice authority, atomic allocations, recovery and actual simulator effects."""
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

import pytest
from pydantic import ValidationError
from scripts.demo_native_banking import fixture,approve,prepared,NOW
from execution_firewall import LocalFirewall,FirewallError,PurchaseRequest
from execution_firewall.banking_models import InvoicePaymentRequest,NativeOperation,NativeSnapshot
from authorization import SignedContract,sign_contract
from financial_ledger import LedgerError


@pytest.fixture
def banking(tmp_path): return fixture(tmp_path/'banking.sqlite')


def test_invoice_success_duplicate_restart_and_exact_payload(banking):
    f=banking;prepared(f)
    result=f.fw.execute(auth=f.agent,operation_id='payment-1')
    assert result['state']=='COMMITTED'
    assert result['obligation']['state']=='SETTLED'
    assert result['obligation']['settled_minor']==10000
    assert result['financial_account']['committed']==10000
    with pytest.raises(FirewallError,match='already_allocated_or_settled'):approve(f,'different-operation')
    fw=LocalFirewall(f.fw.path,clock=lambda:NOW)
    fw.recover_local();fw.execute(auth=f.agent,operation_id='payment-1')
    assert fw.provider.invocation_count(tenant='tenant')==1
    with fw._db() as db:
        payload=db.execute('SELECT * FROM simulated_financial_payloads').fetchone()
        op=NativeOperation.model_validate_json(payload['operation_json'])
        assert op.destination_ref=='synthetic:supplier-a'
        assert op.obligation_id=='inv-1' and 'lines' not in json.loads(payload['operation_json'])
        digests={r[0] for r in db.execute('SELECT digest FROM evidence_bindings')}
        assert digests=={payload['evidence_digest']}
    assert fw.ledger.check_consistency()==[]


@pytest.mark.parametrize('field,value',[('operation_type','BENEFICIARY_TRANSFER'),('operation_type','PURCHASE'),
    ('amount_minor',1),('destination_ref','synthetic:attacker'),('evidence_required',False)])
def test_caller_cannot_select_unimplemented_or_override_fields(field,value):
    data=dict(operation_id='op',contract_id='invoices',revision=1,obligation_id='inv-1')
    with pytest.raises(ValidationError): InvoicePaymentRequest.model_validate({**data,field:value})


def test_banking_signature_version_confusion_rejected(banking):
    signed=sign_contract(banking.contract,banking.key)
    assert signed.envelope_version=='razor-ed25519-v3'
    raw=signed.model_dump(mode='json');raw['envelope_version']='razor-ed25519-v1'
    with pytest.raises(ValidationError): SignedContract.from_json(json.dumps(raw))
    tampered=banking.contract.model_copy(update={'allowed_obligations':('other',)})
    with pytest.raises(ValueError,match='invalid contract signature'):
        banking.fw.registry.verify_signature(signed.model_copy(update={'contract':tampered}))


@pytest.mark.parametrize('kind,change',[
    ('beneficiary',{'destination_ref':'synthetic:new'}),('invoice',{'amount_minor':9000}),
    ('invoice',{'status':'cancelled'}),('invoice',{'status':'disputed'}),
    ('beneficiary',{'status':'revoked'})])
def test_source_changes_restrict_dispatch_and_recovery_releases_once(banking,kind,change):
    f=banking;prepared(f)
    record=f.beneficiary if kind=='beneficiary' else f.invoice
    f.fw.evidence.ingest(auth=f.source,record=record.model_copy(update=change))
    with pytest.raises(FirewallError):f.fw.execute(auth=f.agent,operation_id='payment-1')
    assert f.fw.provider.invocation_count(tenant='tenant')==0
    result=f.fw.recover_undispatched(auth=f.principal)
    assert result[0]['result']=='released'
    assert f.fw.recover_undispatched(auth=f.principal)==[]
    view=f.fw.inspect(auth=f.agent,operation_id='payment-1')
    assert view['financial_account']['available']==20000
    assert view['obligation']['reserved_minor']==0
    assert view['financial_evidence']['recovery_events']
    assert f.fw.ledger.check_consistency()==[]


def test_destination_revision_requires_new_signed_authority(banking):
    f=banking
    f.fw.evidence.ingest(auth=f.source,record=f.beneficiary.model_copy(update={'destination_ref':'synthetic:new'}))
    with pytest.raises(FirewallError,match='authorization_restrictive'):approve(f)
    c=f.contract.model_copy(update={'revision':2,'allowed_destinations':(
        f.contract.allowed_destinations[0].model_copy(update={'destination_ref':'synthetic:new','destination_revision':2}),)})
    f.fw.registry.register(sign_contract(c,f.key))
    a=f.fw.request_contract_approval(auth=f.agent,contract_id=c.contract_id,revision=2)
    f.fw.decide_approval(auth=f.principal,approval_id=a,approve=True)
    f.fw.propose_invoice(auth=f.agent,request=InvoicePaymentRequest(operation_id='new-authority',contract_id='invoices',revision=2,obligation_id='inv-1'))


def test_concurrent_full_invoice_allocation(banking):
    f=banking;approve(f,'one');approve(f,'two')
    def allocate(op):
        try:f.fw.prepare(auth=f.agent,operation_id=op);return 'reserved'
        except FirewallError:return 'restricted'
    with ThreadPoolExecutor(2) as pool: results=list(pool.map(allocate,('one','two')))
    assert sorted(results)==['reserved','restricted']
    assert f.fw.ledger.account(tenant='tenant',contract_id='invoices')['reserved']==10000
    with f.fw._db() as db:assert db.execute('SELECT count(*) FROM invoice_allocations').fetchone()[0]==1


def test_atomic_failure_rolls_back_budget_invoice_binding_and_prepared_state(banking):
    f=banking;approve(f)
    with f.fw._db() as db:
        db.execute("CREATE TRIGGER injected_allocation_failure BEFORE INSERT ON invoice_allocations BEGIN SELECT RAISE(ABORT,'injected'); END")
    with pytest.raises(sqlite3.IntegrityError,match='injected'): f.fw.prepare(auth=f.agent,operation_id='payment-1')
    with f.fw._db() as db:
        assert db.execute('SELECT count(*) FROM financial_reservations').fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM budget_accounts').fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM invoice_allocations').fetchone()[0]==0
        assert db.execute("SELECT state FROM local_operations").fetchone()[0]=='PROPOSED'
    assert f.fw.ledger.check_consistency()==[]


@pytest.mark.parametrize('outcome',['unknown','failure'])
def test_uncertain_and_failed_outcomes_reconcile_exactly_once(banking,outcome):
    f=banking;prepared(f);ref=f.fw._provider_ref('tenant','payment-1')
    f.fw.provider.plan_local_outcome(tenant='tenant',provider_ref=ref,outcome=outcome)
    result=f.fw.execute(auth=f.agent,operation_id='payment-1')
    assert f.fw.recover_undispatched(auth=f.principal,cancel_operation_id='payment-1')==[]
    if outcome=='unknown':
        assert result['obligation']['uncertain_minor']==10000
        assert result['financial_account']['uncertain']==10000
        f.fw.provider.resolve_local_unknown(tenant='tenant',provider_ref=ref,outcome='success')
    f.fw.recover_local();f.fw.recover_local()
    assert f.fw.provider.invocation_count(tenant='tenant')==1
    view=f.fw.inspect(auth=f.agent,operation_id='payment-1')
    assert view['obligation']['state']==('SETTLED' if outcome=='unknown' else 'OPEN')
    assert view['financial_account']['uncertain']==0
    assert f.fw.ledger.check_consistency()==[]


@pytest.mark.parametrize('ordering',['recovery_first','dispatch_first'])
def test_recovery_dispatch_linearization_order(banking,ordering):
    f=banking;prepared(f);entered,release=Event(),Event()
    if ordering=='recovery_first':
        original=f.fw._risk
        def pause(op):entered.set();assert release.wait(10);return original(op)
        f.fw._risk=pause
    else:
        original=f.fw.provider.invoke
        def pause(**kwargs):entered.set();assert release.wait(10);return original(**kwargs)
        f.fw.provider.invoke=pause
    def dispatch():
        try:return f.fw.execute(auth=f.agent,operation_id='payment-1')['state']
        except FirewallError:return 'restricted'
    with ThreadPoolExecutor(1) as pool:
        future=pool.submit(dispatch);assert entered.wait(10)
        recovered=f.fw.recover_undispatched(auth=f.principal,cancel_operation_id='payment-1')
        release.set();result=future.result(10)
    assert result==('CANCELLED' if ordering=='recovery_first' else 'COMMITTED')
    assert bool(recovered)==(ordering=='recovery_first')
    assert f.fw.provider.invocation_count(tenant='tenant')==(0 if ordering=='recovery_first' else 1)


def test_invoice_alias_and_source_identity_cannot_reset_settlement(banking):
    f=banking
    with pytest.raises(FirewallError,match='duplicate_invoice_identity'):
        f.fw.evidence.ingest(auth=f.source,record=f.invoice.model_copy(update={'record_id':'different-id'}))
    with pytest.raises(FirewallError,match='invoice_identity_immutable'):
        f.fw.evidence.ingest(auth=f.source,record=f.invoice.model_copy(update={'invoice_ref':'other'}))


def test_native_history_point_in_time_and_model_isolation(banking):
    from behaviour.features import TrustedFeatureExtractor
    f=banking;approve(f,'one');approve(f,'two')
    first=f.fw.inspect(auth=f.agent,operation_id='one')['intelligence']
    second=f.fw.inspect(auth=f.agent,operation_id='two')['intelligence']
    assert first['prior_native_proposals']==0 and second['prior_native_proposals']==1
    assert first==f.fw.inspect(auth=f.agent,operation_id='one')['intelligence']
    with pytest.raises(ValueError,match='native_operation_requires_native_observation_schema'):
        TrustedFeatureExtractor(f.fw.path).extract(tenant='tenant',operation_id='one')
    def forbidden(*a,**k):raise AssertionError('incompatible model invoked')
    f.fw.risk_evaluator=forbidden
    f.fw.prepare(auth=f.agent,operation_id='one');f.fw.execute(auth=f.agent,operation_id='one')
    assert f.fw.provider.invocation_count(tenant='tenant')==1


def test_approval_and_snapshot_substitution(banking):
    f=banking;approve(f)
    exported=f.fw.evidence.export(auth=f.principal,operation_id='payment-1')
    doc=json.loads(exported['snapshot']['document']);doc['operation_digest']='0'*64
    with pytest.raises(ValidationError):NativeSnapshot.model_validate_json(json.dumps(doc))
    with pytest.raises(FirewallError,match='role_denied'):
        f.fw.recover_undispatched(auth=f.agent,cancel_operation_id='payment-1')
    with pytest.raises(FirewallError,match='role_denied'):
        f.fw.evidence.ingest(auth=f.agent,record=f.invoice)


@pytest.mark.parametrize('mode',['expire','revoke'])
def test_authority_expiry_revocation_recovers_without_dispatch(banking,mode):
    f=banking;prepared(f)
    if mode=='expire':f.fw.clock=lambda:NOW+timedelta(minutes=16)
    else:f.fw.registry.transition(tenant='tenant',contract_id='invoices',revision=1,state='revoked')
    with pytest.raises(FirewallError):f.fw.execute(auth=f.agent,operation_id='payment-1')
    assert f.fw.recover_undispatched(auth=f.principal)[0]['result']=='released'
    assert f.fw.provider.invocation_count(tenant='tenant')==0


def test_purchase_authority_cannot_pay_invoice(tmp_path):
    from tests.test_execution_firewall import setup,AGENT
    fw=setup.__wrapped__(tmp_path)[0]
    with pytest.raises(FirewallError,match='banking_authority_required'):
        fw.propose_invoice(auth=AGENT,request=InvoicePaymentRequest(operation_id='op',contract_id='contract',revision=1,obligation_id='inv-1'))


def test_legacy_orphan_recovery_and_restart(tmp_path):
    from tests.test_execution_firewall import setup,approved,AGENT,PRINCIPAL
    fw=setup.__wrapped__(tmp_path)[0];approved(fw)
    with fw._db() as db: _,op=fw._load_operation(db,fw._actor(AGENT,'agent'),'op')
    # Faithfully reproduce the old reserve-before-final-prepare crash gap.
    r=fw.ledger.reserve(fw._action(op),operation_id='op',canonical_operation_digest=op.digest())
    fw.catalog.provision_product(tenant='t',merchant='shop',sku='rice',category='grocery',price_minor=599999)
    assert fw.recover_undispatched(auth=PRINCIPAL)[0]['result']=='released'
    assert fw.ledger.reservation(tenant='t',reservation_id=r['reservation_id'])['state']=='RELEASED'
    restarted=LocalFirewall(fw.path,clock=fw.clock,risk_evaluator=fw.risk_evaluator)
    assert restarted.recover_undispatched(auth=PRINCIPAL)==[]
    assert restarted.ledger.account(tenant='t',contract_id='contract')['available']==1000000
    assert restarted.provider.invocation_count(tenant='t')==0


def test_evidence_bound_v2_purchase_quantity_execution_and_recovery(tmp_path):
    from tests.test_structured_intent_v2 import setup,propose_approved,AGENT,PRINCIPAL,NOW as PURCHASE_NOW
    from execution_firewall.evidence import FinancialRecord
    fw=setup.__wrapped__(tmp_path)[0]
    source=('t','source','local-source-secret-for-v2-000')
    fw.identities.provision(tenant='t',subject='source',role='financial_source',principal='person',secret=source[2])
    for kind in ('beneficiary','purchase_obligation'):fw.evidence.provision(tenant='t',principal='person',subject='source',kind=kind)
    fw.evidence.ingest(auth=source,record=FinancialRecord(kind='beneficiary',record_id='payee',beneficiary_id='payee',
        destination_ref='synthetic:purchase',valid_until=PURCHASE_NOW+timedelta(days=1)))
    fw.evidence.enroll(tenant='t',merchant='shop')
    for op in ('purchase-success','purchase-cancel'):
        fw.evidence.ingest(auth=source,record=FinancialRecord(kind='purchase_obligation',record_id=op,operation_id=op,
            beneficiary_id='payee',amount_minor=100000,purpose='Buy rice',valid_until=PURCHASE_NOW+timedelta(days=1)))
        propose_approved(fw,op);fw.prepare(auth=AGENT,operation_id=op)
    assert fw.execute(auth=AGENT,operation_id='purchase-success')['state']=='COMMITTED'
    assert fw.recover_undispatched(auth=PRINCIPAL,cancel_operation_id='purchase-cancel')[0]['result']=='released'
    rice=next(r for r in fw.ledger.quantity_account(tenant='t',contract_id='contract') if r['sku']=='rice')
    assert rice['committed']==1 and rice['reserved']==0 and rice['available']==4
    assert fw.ledger.check_consistency()==[]
    assert fw.provider.invocation_count(tenant='t')==1


def test_layer4_native_success_and_duplicate_rejection(banking):
    from layer4_evidence.assembler import EvidenceAssembler
    from layer4_evidence.financial_binding import attach_financial_binding
    f=banking;prepared(f);result=f.fw.execute(auth=f.agent,operation_id='payment-1')
    packet=EvidenceAssembler().assemble(transaction={},mandate_snapshot={},layer1={},layer2={},layer3={},session_timeline=[])
    output=attach_financial_binding(packet,firewall=f.fw,auth=f.principal,operation_id='payment-1',operation_digest=result['operation_digest'])
    assert output['financial_evidence_binding']['obligation_lifecycle']['state']=='SETTLED'
    assert output['financial_evidence_binding']['native_simulator_reference']['effect_id']
    with pytest.raises(FirewallError):approve(f,'duplicate')
    incident=f.fw.banking.incident(auth=f.principal,operation_id='duplicate')
    assert incident['rejected_requests'][0]['reason']=='invoice_already_allocated_or_settled'
    assert incident['financial_evidence'] is None


def test_definitive_failure_allows_fresh_operation_without_duplicate_settlement(banking):
    f=banking;prepared(f)
    f.fw.provider.plan_local_outcome(tenant='tenant',provider_ref=f.fw._provider_ref('tenant','payment-1'),outcome='failure')
    assert f.fw.execute(auth=f.agent,operation_id='payment-1')['state']=='FAILED'
    prepared(f,'fresh-payment')
    assert f.fw.execute(auth=f.agent,operation_id='fresh-payment')['obligation']['settled_minor']==10000
    assert f.fw.provider.invocation_count(tenant='tenant')==2
    with f.fw._db() as db:
        assert db.execute("SELECT count(*) FROM simulated_provider_ops WHERE outcome='success'").fetchone()[0]==1


def test_native_family_cannot_downgrade_to_purchase_authority(banking):
    from authorization import IntentContract
    f=banking
    fields=f.contract.model_dump(include={'contract_id','issuer_id','key_id','tenant_id','principal_id','agent_id','audience',
        'issued_at','not_before','expires_at','currency','max_amount_minor','max_cumulative_minor','objective'})
    legacy=IntentContract(**fields,schema_version='razor-intent-v1',revision=2,allowed_actions=('payment',),
        allowed_merchants=('shop',),allowed_beneficiaries=('payee',),allowed_categories=('grocery',))
    with pytest.raises(ValueError,match='banking_contract_family_version_change_denied'):
        f.fw.registry.register(sign_contract(legacy,f.key))


def test_cross_principal_invoice_source_isolation(banking):
    f=banking
    auth=('tenant','foreign-source','foreign-source-secret-local-000')
    f.fw.identities.provision(tenant='tenant',subject='foreign-source',role='financial_source',principal='foreign',secret=auth[2])
    f.fw.evidence.provision(tenant='tenant',principal='foreign',subject='foreign-source',kind='supplier_invoice')
    f.fw.evidence.ingest(auth=auth,record=f.invoice.model_copy(update={'amount_minor':9000}))
    prepared(f)
    assert f.fw.execute(auth=f.agent,operation_id='payment-1')['obligation']['settled_minor']==10000


def test_recovery_scope_bounds_and_cursor(banking):
    f=banking;approve(f,'a');approve(f,'b')
    first=f.fw.recover_undispatched(auth=f.principal,limit=1)
    assert first==[{'operation_id':'a','result':'retained_eligible'}]
    second=f.fw.recover_undispatched(auth=f.principal,limit=1,after_operation_id='a')
    assert second==[{'operation_id':'b','result':'retained_eligible'}]
    foreign=('tenant','foreign','foreign-principal-secret-000')
    f.fw.identities.provision(tenant='tenant',subject='foreign',role='principal',principal='foreign',secret=foreign[2])
    assert f.fw.recover_undispatched(auth=foreign,cancel_operation_id='a')==[]
    with pytest.raises(FirewallError,match='invalid_recovery_limit'):f.fw.recover_undispatched(auth=f.principal,limit=0)


def test_expiry_crossing_final_checks_cannot_issue_permit(banking):
    f=banking;prepared(f)
    verify=f.fw.evidence.verify
    def advances_after_reservation(db,operation,stage=None,reference=None):
        result=verify(db,operation,stage,reference)
        if stage=='reservation':f.fw.clock=lambda:NOW+timedelta(minutes=16)
        return result
    f.fw.evidence.verify=advances_after_reservation
    with pytest.raises(FirewallError,match='dispatch_authority_expired'):
        f.fw.execute(auth=f.agent,operation_id='payment-1')
    assert f.fw.provider.invocation_count(tenant='tenant')==0
    with f.fw._db() as db:assert db.execute('SELECT count(*) FROM local_permits').fetchone()[0]==0
