"""Phase 9C REST client contracts, role boundaries, actual HTTP and MCP integration."""
import asyncio,copy,hashlib,importlib.metadata,json,os,secrets,subprocess,sys,time
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'sdk/src'))
from razor_sdk import *
from razor_sdk.errors import *
from razor_sdk.transport import Transport,decode,canonical
from scripts.phase09c_fixture import provision,application


@pytest.fixture
def live(tmp_path):
    f=provision(tmp_path)
    with application(f) as (url,requests):
        def client(cls,auth):return cls(url,Credentials(*auth),allow_local_http=True)
        yield f,url,client(AgentClient,f.agent),client(PrincipalClient,f.principal),client(InvestigatorClient,f.investigator),requests


def approve_contract(a,p,cid='invoices'):
    aid=a.request_contract_approval(cid,1)['approval_id'];shown=p.approval(aid)
    return p.decide(aid,approve=True,expected_digest=shown['contract_digest'])


def approve(a,p,oid):
    aid=a.request_approval(oid)['approval_id'];shown=p.approval(aid)
    p.decide(aid,approve=True,expected_digest=shown['operation_digest'],expected_evidence_digest=shown['financial_evidence']['snapshot']['digest'])
    return aid


def test_actual_http_invoice_purchase_roles_and_investigation(live):
    f,url,a,p,i,requests=live
    assert a.capabilities()['supported_operations']==['PURCHASE','SUPPLIER_INVOICE_PAYMENT']
    approve_contract(a,p);a.propose(InvoicePayment('invoice','invoices',1,'inv-1'))
    assert not a.assessment('invoice')['execution_authorized']
    aid=a.request_approval('invoice')['approval_id'];shown=p.approval(aid)
    with pytest.raises(ApprovalRequired):a.reserve('invoice')
    agent_principal=PrincipalClient(url,Credentials(*f.agent),allow_local_http=True)
    with pytest.raises(PermissionDenied):agent_principal.decide(aid,approve=True,expected_digest=shown['operation_digest'])
    p.decide(aid,approve=True,expected_digest=shown['operation_digest'],expected_evidence_digest=shown['financial_evidence']['snapshot']['digest'])
    assert a.approval_status(aid)['state']=='approved'
    a.reserve('invoice');assert a.execute('invoice').locally_committed
    assert a.execute('invoice').state=='COMMITTED'
    with pytest.raises(PolicyDenied):a.propose(InvoicePayment('different-id','invoices',1,'inv-1'))
    approve_contract(a,p,'purchase-budget');a.propose(Purchase('purchase-1','purchase-budget',1,'office-shop',(PurchaseLine('paper',1),)))
    approve(a,p,'purchase-1');a.reserve('purchase-1');assert a.execute('purchase-1').state=='COMMITTED'
    i.sync();case=i.cases()['cases'][0];detail=i.case(case['case_id']);timeline=i.timeline(case['case_id'],limit=1)
    if timeline['next_offset']:
        nextpage=i.timeline(case['case_id'],offset=timeline['next_offset'],cutoff_at=timeline['cutoff_at'],cutoff_sequence=timeline['watermark'])
        assert nextpage['watermark']==timeline['watermark']
    package=i.prepare_package(case['case_id'],expected_version=detail['case']['version'],request_key='test-package')
    export=i.package(case['case_id'],package['package_id'])
    assert verify_package(export['package'],expected_digest=package['package']['content_digest'])['valid']
    assert i.verify_stored_package(case['case_id'],package['package_id'])['valid']
    bad=copy.deepcopy(export['package']);bad['artifacts']['case_summary.json']['changed']=True
    assert not verify_package(bad)['valid']
    wrong=InvestigatorClient(url,Credentials(*f.agent),allow_local_http=True)
    with pytest.raises(PermissionDenied):wrong.action(case['case_id'],expected_version=detail['case']['version'],request_key='bad-role',action='NOTE',reason='deny')
    with pytest.raises(PermissionDenied):wrong.cases()
    assert f.fw.provider.invocation_count(tenant='tenant')==2
    assert len(requests)>25 and not f.fw.ledger.check_consistency()
    assert sum(o['amount_minor'] for o in p.operations()['operations'])==11000


def test_scope_evidence_staleness_and_forged_fields(live):
    f,url,a,p,i,requests=live
    approve_contract(a,p)
    a.propose(InvoicePayment('stale','invoices',1,'inv-1'));approve(a,p,'stale');a.reserve('stale')
    f.fw.evidence.ingest(auth=f.source,record=f.beneficiary.model_copy(update={'destination_ref':'synthetic:changed'}))
    with pytest.raises(StaleEvidence):a.execute('stale')
    assert f.fw.provider.invocation_count(tenant='tenant')==0
    with pytest.raises(PolicyDenied):a.propose(InvoicePayment('substitution','invoices',1,'inv-1'))
    for extra in ({'amount_minor':1.1},{'destination_ref':'synthetic:other'},{'operation_type':'BENEFICIARY_TRANSFER'},{'evidence_required':False}):
        body=InvoicePayment('forged','invoices',1,'inv-1').to_dict();body.update(extra)
        with pytest.raises(InvalidRequest):a._post('invoice-payments',body)
    # There is no source-admin endpoint; SDK class organization cannot grant it.
    with pytest.raises(InvalidRequest) as exc:a._post('financial-sources',{'record_id':'fake'})
    assert exc.value.status in (404,405)
    with pytest.raises(Exception):f.fw.evidence.ingest(auth=f.agent,record=f.beneficiary)
    with pytest.raises(RazorError):a._post('operations/stale/execute',{'provider':'external'})
    assert f.fw.provider.invocation_count(tenant='tenant')==0


def test_tenant_principal_and_agent_isolation(live):
    f,url,a,p,i,requests=live;approve_contract(a,p)
    a.propose(InvoicePayment('private','invoices',1,'inv-1'))
    for tenant,subject,role,principal in [('other','agent','agent','other'),('tenant','other-agent','agent','other'),('tenant','sibling','agent','person')]:
        secret=secrets.token_urlsafe(32)
        f.fw.identities.provision(tenant=tenant,subject=subject,role=role,principal=principal,secret=secret)
        bad=AgentClient(url,Credentials(tenant,subject,secret),allow_local_http=True)
        with pytest.raises(PermissionDenied):bad.status('private')
        assert bad.operations()['operations']==[]
    with pytest.raises(RazorError):PrincipalClient(url,Credentials('tenant','agent','not-the-secret'),allow_local_http=True).pending_approvals()


def test_exact_contract_drift_and_openapi():
    from execution_firewall.models import PurchaseRequest
    from execution_firewall.banking_models import InvoicePaymentRequest
    from main import app
    invoice=InvoicePayment('x','c',1,'inv').to_dict()
    assert InvoicePaymentRequest.model_validate_json(canonical(invoice)).model_dump(mode='json')==invoice
    purchase=Purchase('x','c',1,'m',(PurchaseLine('s',1),)).to_dict()
    assert PurchaseRequest.model_validate_json(canonical(purchase)).model_dump(mode='json')['lines']==purchase['lines']
    schema=app.openapi()['paths']['/v1/local/invoice-payments']['post']['requestBody']['content']['application/json']['schema']
    assert schema['additionalProperties'] is False
    assert schema['properties']['operation_type']['const']=='SUPPLIER_INVOICE_PAYMENT'
    assert set(schema['required'])=={'operation_id','contract_id','revision','obligation_id'}


@pytest.mark.parametrize('value',[True,1.0,'1',None,-1,0,1001])
def test_malformed_quantity_never_coerced(value):
    with pytest.raises(InvalidRequest):PurchaseLine('paper',value).to_dict()


@pytest.mark.parametrize('url',[
    'http://example.com','http://localhost','http://127.0.0.2','https://name:secret@example.com',
    'https://example.com/path','https://example.com?key=x','https://example.com#x','file:///tmp/x',
    'https://example.com:0','https://example.com\n','http://[::ffff:127.0.0.1]'])
def test_insecure_origins_rejected(url):
    with pytest.raises(InvalidRequest):AgentClient(url,Credentials('t','a','never-log'),allow_local_http=True)


def test_security_configuration_and_credential_redaction():
    c=Credentials('t','a','sensitive-secret')
    with pytest.raises(InvalidRequest):AgentClient('http://127.0.0.1',c)
    assert 'sensitive-secret' not in repr(c)
    a=AgentClient('https://example.com',c)
    assert 'sensitive-secret' not in repr(a) and 'sensitive-secret' not in repr(a._transport)
    for key,value in [('read_retries',True),('connect_timeout',float('nan')),('response_timeout',0),('max_response_bytes',10**8)]:
        with pytest.raises(InvalidRequest):AgentClient('https://example.com',c,**{key:value})
    with pytest.raises(TypeError):AgentClient('https://example.com',c,verify=False)
    assert not hasattr(a,'decide') and not hasattr(a,'recover') and not hasattr(a,'ingest')


@pytest.mark.parametrize('raw',[b'{}{}',b'{"x":1,"x":2}',b'{"amount_minor":true}',b'{"total_minor":1.5}',b'{"x":NaN}',b'[]'])
def test_malformed_response_financial_contract(raw):
    with pytest.raises((ValueError,UnicodeError)):decode(raw)


def test_operation_response_requires_real_state():
    with pytest.raises(MalformedResponse):OperationStatus.from_dict({'state':'success'})
    with pytest.raises(MalformedResponse):OperationStatus.from_dict({'state':'PAID','operation_id':'x','operation_digest':'f'*64})
    assert OperationStatus.from_dict({'state':'OUTCOME_UNKNOWN','operation_id':'x','operation_digest':'f'*64}).uncertain


def test_retry_only_reads_and_preserves_operation(monkeypatch):
    transport=Transport('http://127.0.0.1',Credentials('t','a','secret'),allow_local_http=True,read_retries=2)
    calls=[]
    def fail(method,path,body,operation_id):calls.append((method,path,body,operation_id));raise TransportUncertain('ambiguous',uncertain=method!='GET',operation_id=operation_id)
    monkeypatch.setattr(transport,'_once',fail)
    with pytest.raises(TransportUncertain):transport.request('GET','/v1/local/capabilities')
    assert len(calls)==3;calls.clear()
    with pytest.raises(TransportUncertain) as exc:transport.request('POST','/v1/local/operations/x/execute',operation_id='x')
    assert len(calls)==1 and exc.value.uncertain and exc.value.operation_id=='x'


def test_conflicting_local_retry_rejected_without_transport(monkeypatch):
    a=AgentClient('https://example.com',Credentials('t','a','secret'))
    def fail(*args,**kwargs):raise TransportUncertain('timeout',uncertain=True)
    monkeypatch.setattr(a._transport,'request',fail)
    with pytest.raises(TransportUncertain):a.propose(InvoicePayment('same','c',1,'one'))
    with pytest.raises(IdempotencyConflict):a.propose(InvoicePayment('same','c',1,'two'))
    with pytest.raises(UnsupportedOperation):a.propose({'operation_type':'TRANSFER'})


def test_redirect_bounds_and_error_redaction(monkeypatch):
    import http.client
    class Sock:
        def settimeout(self,value):pass
    class Response:
        status=302
        def read(self,n):return b'{}'
        def getheader(self,*args):return 'application/json'
    class Conn:
        def __init__(self,*args,**kwargs):self.sock=Sock()
        def connect(self):pass
        def request(self,*args,**kwargs):pass
        def getresponse(self):return Response()
        def close(self):pass
    monkeypatch.setattr(http.client,'HTTPConnection',Conn)
    a=AgentClient('http://127.0.0.1',Credentials('t','a','secret-value'),allow_local_http=True)
    with pytest.raises(PermissionDenied,match='redirect_rejected'):a.capabilities()
    Response.status=403;Response.read=lambda self,n:b'{"detail":"secret-value"}'
    with pytest.raises(PermissionDenied) as exc:a.capabilities()
    assert 'secret-value' not in str(exc.value) and exc.value.reason_code is None
    Response.status=429;Response.read=lambda self,n:b'too many'
    with pytest.raises(RateLimited):a.capabilities()
    Response.status=200;Response.read=lambda self,n:b'x'*n
    with pytest.raises(MalformedResponse,match='response_too_large'):a.capabilities()


def test_frozen_timeline_and_explicit_recovery():
    from razor_sdk import PrincipalRecoveryClient
    reader=InvestigationReader('https://example.com',Credentials('t','a','secret'))
    with pytest.raises(InvalidRequest):reader.timeline('case',offset=1)
    recovery=PrincipalRecoveryClient('https://example.com',Credentials('t','a','secret'))
    for value in (False,1,'true'):
        with pytest.raises(InvalidRequest):recovery.recover('case',operation_id='x',expected_version=1,request_key='r',confirmed=value,reason='review')


def test_actual_installed_sdk_minimal_client_and_full_demo(tmp_path):
    target=tmp_path/'installed'
    result=subprocess.run([sys.executable,'-m','pip','install','--no-deps','--no-build-isolation','--target',str(target),str(ROOT/'sdk')],capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    env={**os.environ,'PYTHONPATH':str(target),'PYTHONNOUSERSITE':'1'}
    code='import sys,json,time,resource; t=time.perf_counter(); import razor_sdk; import importlib.metadata as m; print(json.dumps({"ms":(time.perf_counter()-t)*1000,"deps":m.requires("razor-financial-sdk"),"forbidden":[x for x in ("torch","numpy","pydantic","sqlite3","httpx","fastapi") if x in sys.modules]}))'
    probe=subprocess.run([sys.executable,'-S','-c',code],capture_output=True,text=True,env=env,check=True)
    data=json.loads(probe.stdout);assert not data['deps'] and not data['forbidden']
    demo=subprocess.run([sys.executable,str(ROOT/'scripts/demo_sdk_integration.py'),'--output',str(tmp_path/'demo')],capture_output=True,text=True,env=env,timeout=100)
    assert demo.returncode==0,demo.stderr[-3000:]
    results=json.loads((tmp_path/'demo/results.json').read_text())
    assert results['unique_simulated_successful_effects']==2 and results['simulator_invocations']==3
    assert results['external_provider_requests']==0 and results['duplicate_effects']==0
    assert results['checks']['timeout']['uncertain'] and results['checks']['mcp']['effects']==0


def test_response_schema_drift_and_advisory_authority_confusion(monkeypatch):
    a=AgentClient('https://example.com',Credentials('t','a','secret'))
    monkeypatch.setattr(a._transport,'request',lambda *a,**k:{})
    with pytest.raises(MalformedResponse):a.capabilities()
    monkeypatch.setattr(a._transport,'request',lambda *a,**k:{'availability':'OK','advisory_only':True,'execution_authorized':True})
    with pytest.raises(MalformedResponse):a.assessment('x')


def test_mcp_v2_manifest_scope_and_privilege_pins(tmp_path):
    from mcp.server import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from razor_mcp.financial_server import FinancialMCPServer,SERVER_ID,FINANCIAL_TOOLS
    f=provision(tmp_path);server=FinancialMCPServer(f.fw,f.agent)
    tools=asyncio.run(MCPServer.list_tools(server))
    server.pins.provision(firewall=f.fw,admin_auth=f.admin,tools=tools,server_id=SERVER_ID)
    assert len(asyncio.run(server.list_tools()))==11
    assert not any(any(w in t for w in ('decide','recover','ingest','reconcile','close')) for t in FINANCIAL_TOOLS)
    changed=[t.model_copy(deep=True) for t in tools];changed[-1].description+=' changed'
    with pytest.raises(ValueError):server.pins.check(changed,server_id=SERVER_ID)
    with pytest.raises(ToolError):asyncio.run(server.call_tool('principal_approve',{}))
    # Version 2 pins cannot satisfy version 1, including identical shared tools.
    with pytest.raises(ValueError):server.pins.check(tools)


def test_external_boundary_rejects_before_transport():
    from payment_provider.policy import require_offline,ExternalExecutionDisabled
    class NetworkTransport:
        called=False
        def request(self,*a,**kw):self.called=True;raise AssertionError('network invoked')
    transport=NetworkTransport()
    with pytest.raises(ExternalExecutionDisabled):require_offline(transport)
    assert not transport.called


def test_principal_recovery_through_actual_http(live):
    from razor_sdk import PrincipalRecoveryClient
    f,url,a,p,i,requests=live;approve_contract(a,p)
    a.propose(InvoicePayment('recoverable','invoices',1,'inv-1'));approve(a,p,'recoverable');a.reserve('recoverable')
    f.fw.evidence.ingest(auth=f.source,record=f.beneficiary.model_copy(update={'destination_ref':'synthetic:changed'}))
    with pytest.raises(StaleEvidence):a.execute('recoverable')
    i.sync();case=i.cases()['cases'][0];cid=case['case_id']
    options={'operation_id':'recoverable','expected_version':i.case(cid)['case']['version'],
        'request_key':'release-confirmed','confirmed':True,'reason':'Cancel stale proven-undispatched operation'}
    wrong=PrincipalRecoveryClient(url,Credentials(*f.agent),allow_local_http=True)
    with pytest.raises(PermissionDenied):wrong.recover(cid,**options)
    recovery=PrincipalRecoveryClient(url,Credentials(*f.principal),allow_local_http=True)
    first=recovery.recover(cid,**options);again=recovery.recover(cid,**options)
    assert first==again
    assert f.fw.ledger.account(tenant='tenant',contract_id='invoices')['reserved']==0
    assert f.fw.provider.invocation_count(tenant='tenant')==0
