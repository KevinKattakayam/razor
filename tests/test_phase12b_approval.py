"""Phase 12A finding P12A-01: principal must bind reviewed evidence."""
from pathlib import Path
import requests
import secrets
from concurrent.futures import ThreadPoolExecutor
import pytest
from execution_firewall import FirewallError
from scripts.phase09c_fixture import provision, application
from execution_firewall.banking_models import InvoicePaymentRequest

def test_missing_and_wrong_reviewed_evidence_cannot_approve(tmp_path: Path):
    f=provision(tmp_path);fw=f.fw
    contract=fw.request_contract_approval(auth=f.agent,contract_id='invoices',revision=1)
    contract_view=fw.inspect_approval(auth=f.principal,approval_id=contract)
    fw.decide_approval(auth=f.principal,approval_id=contract,approve=True,expected_digest=contract_view['contract_digest'])
    fw.propose_invoice(auth=f.agent,request=InvoicePaymentRequest(operation_id='bound',contract_id='invoices',revision=1,obligation_id='inv-1'))
    aid=fw.request_transaction_approval(auth=f.agent,operation_id='bound')
    shown=fw.inspect_approval(auth=f.principal,approval_id=aid)
    auth=(f.principal[0]+'/'+f.principal[1],f.principal[2])
    endpoint='/v1/local/approvals/'+aid+'/decide'
    body={'approve':True,'expected_digest':shown['operation_digest']}
    with application(f) as (url,_):
        for evidence in (None,'','not-a-digest','0'*64):
            candidate=dict(body)
            if evidence is not None:candidate['expected_evidence_digest']=evidence
            response=requests.post(url+endpoint,json=candidate,auth=auth,timeout=5)
            assert response.status_code==403
            assert fw.inspect_approval(auth=f.principal,approval_id=aid)['state']=='pending'
            assert fw.provider.invocation_count(tenant='tenant')==0
        candidate={**body,'expected_evidence_digest':shown['financial_evidence']['snapshot']['digest']}
        response=requests.post(url+endpoint,json=candidate,auth=auth,timeout=5)
        assert response.status_code==200 and response.json()['state']=='approved'
    fw.prepare(auth=f.agent,operation_id='bound')
    assert fw.execute(auth=f.agent,operation_id='bound')['state']=='COMMITTED'
    assert fw.provider.invocation_count(tenant='tenant')==1

def test_valid_foreign_identity_cannot_read_or_approve_and_concurrent_decision_is_single(tmp_path):
    f=provision(tmp_path);fw=f.fw
    contract=fw.request_contract_approval(auth=f.agent,contract_id='invoices',revision=1)
    fw.decide_approval(auth=f.principal,approval_id=contract,approve=True)
    fw.propose_invoice(auth=f.agent,request=InvoicePaymentRequest(operation_id='private',contract_id='invoices',revision=1,obligation_id='inv-1'))
    aid=fw.request_transaction_approval(auth=f.agent,operation_id='private')
    shown=fw.inspect_approval(auth=f.principal,approval_id=aid)
    foreign=('other-tenant','foreign-agent',secrets.token_urlsafe(24))
    fw.identities.provision(tenant=foreign[0],subject=foreign[1],role='agent',principal='other-person',secret=foreign[2])
    with pytest.raises(FirewallError):fw.inspect(auth=foreign,operation_id='private')
    with pytest.raises(FirewallError):fw.decide_approval(auth=f.agent,approval_id=aid,approve=True,
        expected_digest=shown['operation_digest'],expected_evidence_digest=shown['financial_evidence']['snapshot']['digest'])
    def decide(_):
        try:return fw.decide_approval(auth=f.principal,approval_id=aid,approve=True,
            expected_digest=shown['operation_digest'],expected_evidence_digest=shown['financial_evidence']['snapshot']['digest'])['state']
        except FirewallError as exc:return str(exc)
    with ThreadPoolExecutor(max_workers=2) as pool:out=list(pool.map(decide,range(2)))
    assert sorted(out)==['approval_not_pending','approved']
    with fw._db() as db:
        assert db.execute("SELECT count(*) FROM local_approvals WHERE approval_id=? AND state='approved'",(aid,)).fetchone()[0]==1
        assert db.execute("SELECT count(*) FROM financial_reservations").fetchone()[0]==0
    assert fw.provider.invocation_count(tenant='tenant')==0
