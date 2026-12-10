"""Scripted proposal; no hosted AI and no principal credentials."""
from razor_sdk import AgentClient,InvoicePayment
from common import arguments,credentials
p=arguments('Propose an authorized local supplier invoice payment')
p.add_argument('--operation-id',required=True);p.add_argument('--contract-id',default='invoices')
p.add_argument('--obligation-id',default='inv-1');p.add_argument('--request-contract-approval',action='store_true')
a=p.parse_args();client=AgentClient(a.url,credentials(a.credentials),allow_local_http=True)
print(client.capabilities())
if a.request_contract_approval:print(client.request_contract_approval(a.contract_id,1))
else:
    operation=client.propose(InvoicePayment(a.operation_id,a.contract_id,1,a.obligation_id))
    print({'operation_id':operation.operation_id,'state':operation.state,'assessment':client.assessment(operation.operation_id)})
    print(client.request_approval(operation.operation_id))
