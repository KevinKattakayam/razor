"""Native supplier-invoice simulator fixture and reproducible persisted scenarios."""
import argparse
import json
import secrets
import sys
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime,timedelta,timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Event

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from authorization import sign_contract
from authorization.banking import BankingContract
from execution_firewall import LocalFirewall,FirewallError
from execution_firewall.banking_models import InvoiceRecord,BeneficiaryRecord,InvoicePaymentRequest

NOW=datetime(2026,12,10,tzinfo=timezone.utc)


def fixture(path):
    fw=LocalFirewall(path,clock=lambda:NOW)
    actors={}
    for role,subject in [('principal','person'),('agent','agent'),('financial_source','source')]:
        auth=('tenant',subject,secrets.token_urlsafe(32)); actors[role]=auth
        fw.identities.provision(tenant='tenant',subject=subject,role=role,principal='person',secret=auth[2])
    for kind in ('financial_beneficiary','supplier_invoice'):
        fw.evidence.provision(tenant='tenant',principal='person',subject='source',kind=kind)
    beneficiary=BeneficiaryRecord(record_id='payee',supplier_id='supplier',destination_ref='synthetic:supplier-a',valid_until=NOW+timedelta(days=1))
    invoice=InvoiceRecord(record_id='inv-1',supplier_id='supplier',beneficiary_id='payee',invoice_ref='INV-2026-001',
        amount_minor=10000,purpose='Pay supplier invoice',valid_until=NOW+timedelta(days=1))
    for record in (beneficiary,invoice): fw.evidence.ingest(auth=actors['financial_source'],record=record)
    key=Ed25519PrivateKey.generate()
    fw.registry.provision_key(tenant='tenant',issuer='issuer',key_id='key',
        public_key=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw),
        valid_from=NOW-timedelta(days=1),valid_until=NOW+timedelta(days=2))
    contract=BankingContract(schema_version='razor-banking-authority-v3',contract_id='invoices',revision=1,
        issuer_id='issuer',key_id='key',tenant_id='tenant',principal_id='person',agent_id='agent',audience='razor',
        issued_at=NOW-timedelta(minutes=1),not_before=NOW-timedelta(minutes=1),expires_at=NOW+timedelta(days=1),
        currency='INR',max_amount_minor=10000,max_cumulative_minor=20000,
        allowed_operation_types=('SUPPLIER_INVOICE_PAYMENT',),allowed_suppliers=('supplier',),allowed_obligations=('inv-1',),
        allowed_destinations=({'beneficiary_id':'payee','destination_ref':'synthetic:supplier-a','destination_revision':1},),
        approved_purposes=('Pay supplier invoice',),objective='Settle authorized supplier obligations')
    fw.registry.register(sign_contract(contract,key))
    aid=fw.request_contract_approval(auth=actors['agent'],contract_id='invoices',revision=1)
    fw.decide_approval(auth=actors['principal'],approval_id=aid,approve=True)
    return SimpleNamespace(fw=fw,agent=actors['agent'],principal=actors['principal'],source=actors['financial_source'],
        key=key,contract=contract,invoice=invoice,beneficiary=beneficiary)


def approve(f,operation_id='payment-1'):
    f.fw.propose_invoice(auth=f.agent,request=InvoicePaymentRequest(operation_id=operation_id,contract_id='invoices',revision=1,obligation_id='inv-1'))
    aid=f.fw.request_transaction_approval(auth=f.agent,operation_id=operation_id)
    shown=f.fw.inspect_approval(auth=f.principal,approval_id=aid)
    f.fw.decide_approval(auth=f.principal,approval_id=aid,approve=True,
        expected_digest=shown['operation_digest'],expected_evidence_digest=shown['financial_evidence']['snapshot']['digest'])
    return aid


def prepared(f,operation_id='payment-1'):
    approve(f,operation_id)
    return f.fw.prepare(auth=f.agent,operation_id=operation_id)


def purchase_control(f):
    from authorization import IntentContractV2,ProductIdentity,ProductLimit
    from execution_firewall import PurchaseRequest
    from execution_firewall.evidence import FinancialRecord
    fw=f.fw
    fw.catalog.provision_merchant(tenant='tenant',merchant='office-shop',beneficiary='shop-payee')
    fw.catalog.provision_product(tenant='tenant',merchant='office-shop',sku='paper',category='office',price_minor=1000)
    product=ProductIdentity(merchant_id='office-shop',sku='paper')
    c=IntentContractV2(schema_version='razor-intent-v2',contract_id='purchase-budget',revision=1,
        issuer_id='issuer',key_id='key',tenant_id='tenant',principal_id='person',agent_id='agent',audience='razor',
        issued_at=NOW-timedelta(minutes=1),not_before=NOW-timedelta(minutes=1),expires_at=NOW+timedelta(days=1),
        currency='INR',max_amount_minor=1000,max_cumulative_minor=5000,allowed_actions=('payment',),
        allowed_merchants=('office-shop',),allowed_beneficiaries=('shop-payee',),allowed_categories=('office',),
        objective='Buy office paper',allowed_products=(product,),product_limits=(ProductLimit(product=product,
            max_per_operation=1,max_cumulative=5,max_unit_price_minor=1000),))
    fw.registry.register(sign_contract(c,f.key))
    a=fw.request_contract_approval(auth=f.agent,contract_id=c.contract_id,revision=1)
    fw.decide_approval(auth=f.principal,approval_id=a,approve=True)
    for kind in ('beneficiary','purchase_obligation'):
        fw.evidence.provision(tenant='tenant',principal='person',subject='source',kind=kind)
    fw.evidence.ingest(auth=f.source,record=FinancialRecord(kind='beneficiary',record_id='shop-payee',beneficiary_id='shop-payee',
        destination_ref='synthetic:office-shop',valid_until=NOW+timedelta(days=1)))
    fw.evidence.enroll(tenant='tenant',merchant='office-shop')
    fw.risk_evaluator=lambda op:({'verdict':'pass','risk_score':0.01,'evidence':{}},{'verdict':'clear'})
    for op in ('purchase-1','purchase-cancel'):
        fw.evidence.ingest(auth=f.source,record=FinancialRecord(kind='purchase_obligation',record_id=op,operation_id=op,
            beneficiary_id='shop-payee',amount_minor=1000,purpose=c.objective,valid_until=NOW+timedelta(days=1)))
        fw.propose(auth=f.agent,request=PurchaseRequest(contract_id=c.contract_id,revision=1,operation_id=op,
            merchant_id='office-shop',action='payment',lines=({'sku':'paper','quantity':1},)))
        a=fw.request_transaction_approval(auth=f.agent,operation_id=op)
        shown=fw.inspect_approval(auth=f.principal,approval_id=a)
        fw.decide_approval(auth=f.principal,approval_id=a,approve=True,
            expected_digest=shown['operation_digest'],expected_evidence_digest=shown['financial_evidence']['snapshot']['digest'])
        fw.prepare(auth=f.agent,operation_id=op)
    result=fw.execute(auth=f.agent,operation_id='purchase-1')
    released=fw.recover_undispatched(auth=f.principal,cancel_operation_id='purchase-cancel')
    quantities=fw.ledger.quantity_account(tenant='tenant',contract_id=c.contract_id)
    assert result['state']=='COMMITTED' and quantities[0]['committed']==1 and quantities[0]['reserved']==0
    return {'recovery':released,'status':fw.inspect(auth=f.agent,operation_id='purchase-1'),'quantities':quantities}


def run(output):
    output.mkdir(parents=True,exist_ok=False)
    rows=[]
    for scenario in ('success_duplicate_restart','changed_destination','changed_invoice','competing_allocation',
                     'safe_recovery','recovery_wins','dispatch_wins','uncertain_reconciliation','definitive_failure'):
        directory=output/scenario;directory.mkdir()
        f=fixture(directory/'local.sqlite');fw=f.fw
        findings=[]
        if scenario=='competing_allocation':
            approve(f,'payment-1');approve(f,'payment-2')
            def allocate(op):
                try: fw.prepare(auth=f.agent,operation_id=op);return 'reserved'
                except ValueError as exc:return str(exc)
            with ThreadPoolExecutor(2) as pool: findings=list(pool.map(allocate,['payment-1','payment-2']))
            assert findings.count('reserved')==1
        else:
            prepared(f)
            if scenario in ('changed_destination','changed_invoice','safe_recovery'):
                record=(f.beneficiary.model_copy(update={'destination_ref':'synthetic:substituted'}) if scenario=='changed_destination'
                    else f.invoice.model_copy(update={'amount_minor':9000}))
                fw.evidence.ingest(auth=f.source,record=record)
                try: fw.execute(auth=f.agent,operation_id='payment-1');raise AssertionError('stale evidence dispatched')
                except FirewallError as exc: findings.append(str(exc))
                if scenario=='safe_recovery':
                    findings.append(fw.recover_undispatched(auth=f.principal));findings.append(fw.recover_undispatched(auth=f.principal))
            elif scenario in ('recovery_wins','dispatch_wins'):
                entered,release=Event(),Event()
                if scenario=='recovery_wins':
                    original=fw._risk
                    def pause(op):
                        entered.set();assert release.wait(10);return original(op)
                    fw._risk=pause
                else:
                    original=fw.provider.invoke
                    def pause(**kwargs):
                        entered.set();assert release.wait(10);return original(**kwargs)
                    fw.provider.invoke=pause
                def dispatch():
                    try:return fw.execute(auth=f.agent,operation_id='payment-1')['state']
                    except FirewallError as exc:return str(exc)
                with ThreadPoolExecutor(1) as pool:
                    future=pool.submit(dispatch);assert entered.wait(10)
                    findings.append(fw.recover_undispatched(auth=f.principal,cancel_operation_id='payment-1'))
                    release.set();findings.append(future.result(10))
            else:
                ref=fw._provider_ref('tenant','payment-1')
                if scenario in ('uncertain_reconciliation','definitive_failure'):
                    fw.provider.plan_local_outcome(tenant='tenant',provider_ref=ref,
                        outcome='unknown' if scenario=='uncertain_reconciliation' else 'failure')
                findings.append(fw.execute(auth=f.agent,operation_id='payment-1'))
                if scenario=='uncertain_reconciliation':
                    findings.append(fw.recover_undispatched(auth=f.principal,cancel_operation_id='payment-1'))
                    fw.provider.resolve_local_unknown(tenant='tenant',provider_ref=ref,outcome='success')
                    fw.recover_local();fw.recover_local()
                if scenario=='success_duplicate_restart':
                    try: approve(f,'duplicate-payment');raise AssertionError('duplicate invoice accepted')
                    except FirewallError as exc:findings.append(str(exc))
                    fw=LocalFirewall(fw.path,clock=lambda:NOW);fw.recover_local()
                    fw.execute(auth=f.agent,operation_id='payment-1')
        with fw._db() as db:
            effects=db.execute("SELECT count(*) FROM simulated_provider_ops WHERE outcome='success'").fetchone()[0]
        rows.append({'scenario':scenario,'findings':findings,'status':fw.inspect(auth=f.agent,operation_id='payment-1'),
            'simulator_invocations':fw.provider.invocation_count(tenant='tenant'),'unique_successful_effects':effects,
            'consistency_errors':fw.ledger.check_consistency()})
    directory=output/'purchase_control';directory.mkdir()
    f=fixture(directory/'local.sqlite')
    control=purchase_control(f)
    with f.fw._db() as db:
        effects=db.execute("SELECT count(*) FROM simulated_provider_ops WHERE outcome='success'").fetchone()[0]
    rows.append({'scenario':'purchase_control','findings':control,'simulator_invocations':f.fw.provider.invocation_count(tenant='tenant'),
        'unique_successful_effects':effects,'consistency_errors':f.fw.ledger.check_consistency()})
    result={'run_version':'razor-native-invoice-demo-v1','classification':'offline_local_simulation',
        'external_requests':0,'neural_requests':0,'scenarios':rows}
    (output/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps([{k:r[k] for k in ('scenario','simulator_invocations','unique_successful_effects','consistency_errors')} for r in rows],indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    run(parser.parse_args().output)
