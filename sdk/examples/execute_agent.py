"""No automatic write retries; inspect the same operation after any ambiguous response."""
from razor_sdk import AgentClient
from razor_sdk.errors import TransportUncertain
from common import arguments,credentials
p=arguments('Request controlled local execution after independent principal approval')
p.add_argument('--operation-id',required=True);a=p.parse_args()
client=AgentClient(a.url,credentials(a.credentials),allow_local_http=True)
try:
    current=client.status(a.operation_id)
    if current.state=='PROPOSED':client.reserve(a.operation_id)
    print(client.execute(a.operation_id))
except TransportUncertain:
    print('Outcome may be uncertain. Inspect the SAME operation; do not create a replacement payment.')
    print(client.status(a.operation_id))
