"""Principal process displays exact facts, then requires explicit interactive confirmation."""
from razor_sdk import PrincipalClient
from common import arguments,credentials
p=arguments('Inspect and independently approve a local development financial operation')
p.add_argument('--approval-id',required=True);a=p.parse_args()
client=PrincipalClient(a.url,credentials(a.credentials),allow_local_http=True)
shown=client.approval(a.approval_id)
print(shown)
if input('Type APPROVE after reviewing these exact financial facts: ')!='APPROVE':raise SystemExit('No decision sent')
print(client.decide(a.approval_id,approve=True,
    expected_digest=shown['operation_digest'] if shown['kind']=='transaction' else shown['contract_digest'],
    expected_evidence_digest=shown.get('financial_evidence',{}).get('snapshot',{}).get('digest')))
