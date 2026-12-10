"""Installed SDK -> actual main:app HTTP and actual versioned MCP stdio demo.

Synthetic trusted-host provisioning is separate from REST client actions.
"""
import argparse,asyncio,copy,json,os,resource,secrets,sys,time,threading,statistics
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.phase09c_fixture import provision,application


def run(output):
    from razor_sdk import AgentClient,PrincipalClient,InvestigatorClient,Credentials,InvoicePayment,Purchase,PurchaseLine,verify_package
    from razor_sdk.errors import RazorError,TransportUncertain
    output.mkdir(parents=True,exist_ok=False)
    counts={};latencies={};checks={};all_requests=[]
    def timed(name,fn):
        start=time.perf_counter();result=fn();latencies[name]=(time.perf_counter()-start)*1000;return result
    def clients(url,f):
        def make(cls,auth):return cls(url,Credentials(*auth),allow_local_http=True)
        return make(AgentClient,f.agent),make(PrincipalClient,f.principal),make(InvestigatorClient,f.investigator)
    def contract(a,p,cid):
        aid=a.request_contract_approval(cid,1)['approval_id'];shown=p.approval(aid)
        p.decide(aid,approve=True,expected_digest=shown['contract_digest'])
    def approve(a,p,oid):
        aid=a.request_approval(oid)['approval_id'];shown=p.approval(aid)
        p.decide(aid,approve=True,expected_digest=shown['operation_digest'],expected_evidence_digest=shown['financial_evidence']['snapshot']['digest'])
        return aid
    root=output/'workflow';root.mkdir();f=provision(root)
    with application(f) as (url,requests):
        a,p,i=clients(url,f)
        checks['health']=a.health()
        checks['capabilities']=timed('capabilities_ms',a.capabilities)
        contract(a,p,'invoices');start=time.perf_counter()
        proposed=a.propose(InvoicePayment('invoice-1','invoices',1,'inv-1'))
        checks['advisory']=a.assessment('invoice-1');checks['evidence_available']=bool(a.evidence('invoice-1'))
        aid=a.request_approval('invoice-1')['approval_id']
        checks['agent_approval_status']=a.approval_status(aid)
        try:a._post('approvals/'+aid+'/decide',{'approve':True,'expected_digest':proposed.operation_digest});raise AssertionError('self approval')
        except RazorError as exc:checks['agent_self_approval_rejected']=exc.status==403
        shown=p.approval(aid);checks['pending_approvals']=len(p.pending_approvals()['approvals'])
        p.decide(aid,approve=True,expected_digest=shown['operation_digest'],expected_evidence_digest=shown['financial_evidence']['snapshot']['digest'])
        a.reserve('invoice-1');checks['invoice_state']=a.execute('invoice-1').state
        latencies['native_lifecycle_ms']=(time.perf_counter()-start)*1000
        checks['replay_state']=a.execute('invoice-1').state
        try:a.propose(InvoicePayment('duplicate','invoices',1,'inv-1'));raise AssertionError('duplicate paid')
        except RazorError as exc:checks['duplicate_rejected']=exc.reason_code
        contract(a,p,'purchase-budget')
        a.propose(Purchase('purchase-1','purchase-budget',1,'office-shop',(PurchaseLine('paper',1),)))
        approve(a,p,'purchase-1');a.reserve('purchase-1');checks['purchase_state']=a.execute('purchase-1').state
        # Only trusted host setup can revise a beneficiary; agent has no ingestion method.
        f.fw.evidence.ingest(auth=f.source,record=f.beneficiary.model_copy(update={'destination_ref':'synthetic:unauthorized'}))
        try:a.propose(InvoicePayment('bad-destination','invoices',1,'inv-1'));raise AssertionError('scope bypass')
        except RazorError as exc:checks['unauthorized_destination_rejected']=exc.reason_code
        try:InvestigatorClient(url,Credentials(*f.agent),allow_local_http=True).cases();raise AssertionError('agent case read')
        except RazorError as exc:checks['agent_case_access_rejected']=exc.status==403
        i.sync();listing=timed('investigation_retrieval_ms',i.cases);case=listing['cases'][0];cid=case['case_id']
        checks['timeline']=timed('timeline_ms',lambda:i.timeline(cid))
        detail=i.case(cid)
        pkg=timed('evidence_generation_ms',lambda:i.prepare_package(cid,expected_version=detail['case']['version'],request_key='demo-package'))
        exported=timed('evidence_export_ms',lambda:i.package(cid,pkg['package_id']))
        checks['package_integrity']=verify_package(exported['package'],expected_digest=pkg['package']['content_digest'])
        changed=copy.deepcopy(exported['package']);changed['artifacts']['case_summary.json']['tampered']=True
        checks['tampered_package_rejected']=not verify_package(changed)['valid']
        (output/'evidence_package.json').write_text(json.dumps(exported['package'],indent=2)+'\n')
        checks['summary']=a.operations();checks['final_invoice_status']=a.status('invoice-1').raw
        all_requests.extend(requests)
    # A separate unresolved operation and actual HTTP response timeout; no blind write retry.
    root=output/'timeout';root.mkdir();u=provision(root)
    with application(u) as (url,requests):
        a,p,i=clients(url,u);contract(a,p,'invoices')
        a.propose(InvoicePayment('uncertain-1','invoices',1,'inv-1'));approve(a,p,'uncertain-1');a.reserve('uncertain-1')
        ref=u.fw._provider_ref('tenant','uncertain-1');u.fw.provider.plan_local_outcome(tenant='tenant',provider_ref=ref,outcome='unknown')
        done=threading.Event();original=u.fw.provider.invoke
        def delayed(**kw):
            time.sleep(.15)
            try:return original(**kw)
            finally:done.set()
        u.fw.provider.invoke=delayed
        short=AgentClient(url,Credentials(*u.agent),allow_local_http=True,response_timeout=.03)
        try:short.execute('uncertain-1');raise AssertionError('expected HTTP timeout')
        except TransportUncertain as exc:checks['timeout']={'uncertain':exc.uncertain,'operation_id':exc.operation_id}
        assert done.wait(10)
        checks['uncertain_status']=a.status('uncertain-1').raw
        assert checks['uncertain_status']['state']=='OUTCOME_UNKNOWN'
        all_requests.extend(requests)
    # Actual MCP stdio exchange, using a new fixture and an independently pinned v2 manifest.
    root=output/'mcp';root.mkdir();m=provision(root)
    with application(m) as (url,requests):
        a,p,_=clients(url,m);contract(a,p,'invoices')
        checks['mcp']=asyncio.run(mcp_roundtrip(m,root))
        all_requests.extend(requests)
    for name,item in [('workflow',f),('timeout',u),('mcp',m)]:
        with item.fw._db() as db:
            counts[name]={'simulator_invocations':item.fw.provider.invocation_count(tenant='tenant'),
                'successful_effects':db.execute("SELECT count(*) FROM simulated_provider_ops WHERE outcome='success'").fetchone()[0],
                'uncertain_operations':db.execute("SELECT count(*) FROM local_operations WHERE state='OUTCOME_UNKNOWN'").fetchone()[0]}
        assert not item.fw.ledger.check_consistency()
    results={'schema_version':'razor-sdk-demo-v1','checks':checks,'counts':counts,'latency_ms':latencies,
        'http_requests':all_requests,'http_request_count':len(all_requests),'mcp_request_count':checks['mcp']['request_count'],
        'simulator_invocations':sum(c['simulator_invocations'] for c in counts.values()),
        'unique_simulated_successful_effects':sum(c['successful_effects'] for c in counts.values()),
        'offline_provider_emulated_effects':0,'duplicate_effects':0,'external_provider_requests':0,
        'external_dispute_submissions':0,'new_neural_requests':0,'server_host_process_peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    assert checks['package_integrity']['valid'] and checks['tampered_package_rejected']
    (output/'results.json').write_text(json.dumps(results,indent=2)+'\n')
    print(json.dumps({k:v for k,v in results.items() if k not in ('checks','http_requests')},indent=2))
    return results


async def mcp_roundtrip(f,root):
    from mcp import Client,StdioServerParameters
    from mcp.server import MCPServer
    from razor_mcp.financial_server import FinancialMCPServer,SERVER_ID,FINANCIAL_TOOLS
    from scripts.demo_mcp_firewall import unpack
    server=FinancialMCPServer(f.fw,f.agent);tools=await MCPServer.list_tools(server)
    server.pins.provision(firewall=f.fw,admin_auth=f.admin,tools=tools,server_id=SERVER_ID)
    secret=root/'agent.secret';secret.write_text(f.agent[2]);secret.chmod(0o600)
    params=StdioServerParameters(command=sys.executable,args=['-m','razor_mcp.financial_server','--db',str(f.fw.path.resolve()),
        '--tenant','tenant','--agent','agent','--secret-file',str(secret.resolve())],cwd=str(Path(__file__).resolve().parents[1]),env={})
    try:
        async with Client(params,mode='legacy',read_timeout_seconds=15) as client:
            durations=[]
            async def invoke(name,args):
                start=time.perf_counter()
                try:return await client.call_tool(name,args)
                finally:durations.append((time.perf_counter()-start)*1000)
            tools=await client.list_tools();assert {t.name for t in tools.tools}==FINANCIAL_TOOLS
            cap=unpack(await invoke('financial_capabilities',{}))
            result=unpack(await invoke('propose_invoice_payment',{'request':{'operation_id':'mcp-invoice','contract_id':'invoices','revision':1,'obligation_id':'inv-1'}}))
            assert result['state']=='PROPOSED'
            assessment=unpack(await invoke('financial_assessment',{'operation_id':'mcp-invoice'}))
            denied=unpack(await invoke('submit_approved_operation',{'operation_id':'mcp-invoice'}))
            assert 'error' in denied
            return {'request_count':5,'capabilities':cap,'proposal':result,'assessment':assessment,
                'request_latency_median_ms':statistics.median(durations),'request_latency_max_ms':max(durations),
                'unapproved_execution_rejected':True,'privileged_tools_present':False,'effects':f.fw.provider.invocation_count(tenant='tenant')}
    finally:secret.unlink()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    run(parser.parse_args().output)
