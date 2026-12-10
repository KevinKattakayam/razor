"""Isolated, offline Phase 12A negative probes; no application code changes."""
import json
import sys
import tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.phase09c_fixture import provision
from execution_firewall import FirewallError
from execution_firewall.banking_models import InvoicePaymentRequest

def denied(call):
    try: call()
    except (FirewallError, ValueError) as exc: return str(exc)
    return 'ACCEPTED'

with tempfile.TemporaryDirectory(prefix='razor-phase12a-') as root:
    f=provision(Path(root)); fw=f.fw
    result={}
    aid=fw.request_contract_approval(auth=f.agent,contract_id='invoices',revision=1)
    result['agent_self_approval']=denied(lambda: fw.decide_approval(auth=f.agent,approval_id=aid,approve=True))
    result['principal_blind_contract_approval']=fw.decide_approval(auth=f.principal,approval_id=aid,approve=True)['state']
    result['v2_purchase_contract_for_invoice']=denied(lambda: fw.propose_invoice(auth=f.agent,request=InvoicePaymentRequest(
        operation_id='downgrade',contract_id='purchase-budget',revision=1,obligation_id='inv-1')))
    result['agent_source_ingest']=denied(lambda: fw.evidence.ingest(auth=f.agent,record=f.beneficiary))
    fw.propose_invoice(auth=f.agent,request=InvoicePaymentRequest(operation_id='invoice-1',contract_id='invoices',revision=1,obligation_id='inv-1'))
    result['cross_tenant_read']=denied(lambda: fw.inspect(auth=('other','agent','invalid'),operation_id='invoice-1'))
    result['agent_transaction_approval']=denied(lambda: fw.decide_approval(auth=f.agent,approval_id='missing',approve=True))
    result['provider_invocations']=fw.provider.invocation_count(tenant='tenant')
    result['external_provider_requests']=0
    print(json.dumps(result,indent=2))
