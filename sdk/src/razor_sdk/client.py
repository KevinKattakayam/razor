"""Role-specific REST interfaces; server authentication remains authoritative."""
import hashlib
from urllib.parse import quote,urlencode
from .transport import Transport,canonical
from .models import *
from .errors import IdempotencyConflict,InvalidRequest,UnsupportedOperation,MalformedResponse


def segment(value):return quote(identifier(value),safe='')
def path(base,query):
    return base+('?' + urlencode({k:v for k,v in query.items() if v is not None}) if any(v is not None for v in query.values()) else '')


class ReadClient:
    def __init__(self,base_url,credentials,**options):
        self._transport=Transport(base_url,credentials,**options)
    def __repr__(self):return f'<{type(self).__name__} credentials=REDACTED>'
    def _get(self,route,**query):
        data=self._transport.request('GET',path('/v1/local/'+route,query))
        required={}
        if route=='capabilities':required={'schema_version':str,'supported_operations':list,'external_execution_enabled':bool}
        elif route=='overview/operations':required={'schema_version':str,'operations':list}
        elif route=='principal/pending-approvals':required={'schema_version':str,'approvals':list}
        elif route=='investigations/cases':required={'cases':list}
        elif route.endswith('/assessment'):required={'advisory_only':bool,'execution_authorized':bool,'availability':str}
        elif route.startswith('investigations/') and route.endswith('/timeline'):
            required={'entries':list,'cutoff_at':str,'watermark':int,'gaps':list}
        if any(type(data.get(k)) is not t for k,t in required.items()):raise MalformedResponse('response_contract_drift')
        if route=='capabilities' and data['schema_version']!='razor-developer-capabilities-v1':raise MalformedResponse('unsupported_capability_version')
        if route.endswith('/assessment') and (data['advisory_only'] is not True or data['execution_authorized'] is not False):
            raise MalformedResponse('advisory_authority_confusion')
        return data
    def _post(self,route,body=None,*,operation_id=None,**query):
        return self._transport.request('POST',path('/v1/local/'+route,query),body,operation_id)
    def health(self)->JSON:return self._transport.request('GET','/health')
    def capabilities(self)->JSON:return self._get('capabilities')
    def operations(self,*,limit=50,after_operation_id=None)->JSON:
        integer(limit,1,100);return self._get('overview/operations',limit=limit,after_operation_id=after_operation_id)


class AgentClient(ReadClient):
    def __init__(self,*args,**kwargs):super().__init__(*args,**kwargs);self._proposals={}
    def propose(self,request:InvoicePayment|Purchase)->OperationStatus:
        if not isinstance(request,(InvoicePayment,Purchase)):raise UnsupportedOperation('unsupported_operation')
        body=request.to_dict();fingerprint=hashlib.sha256(canonical(body)).hexdigest()
        old=self._proposals.get(request.operation_id)
        if old and old!=fingerprint:raise IdempotencyConflict('conflicting_local_operation_identity',operation_id=request.operation_id)
        self._proposals[request.operation_id]=fingerprint
        route='invoice-payments' if isinstance(request,InvoicePayment) else 'operations'
        return OperationStatus.from_dict(self._post(route,body,operation_id=request.operation_id))
    def status(self,operation_id)->OperationStatus:
        return OperationStatus.from_dict(self._get('operations/'+segment(operation_id)))
    def assessment(self,operation_id)->AdvisoryAssessment:
        return self._get('operations/'+segment(operation_id)+'/assessment')
    def evidence(self,operation_id)->JSON:return self._get('operations/'+segment(operation_id)+'/evidence')
    def request_contract_approval(self,contract_id,revision)->ApprovalView:
        integer(revision);return self._post(f'contracts/{segment(contract_id)}/{revision}/approval-requests')
    def request_approval(self,operation_id)->ApprovalView:
        return self._post('operations/'+segment(operation_id)+'/approval-requests',operation_id=operation_id)
    def approval_status(self,approval_id)->ApprovalView:return self._get('agent/approvals/'+segment(approval_id))
    def reserve(self,operation_id)->OperationStatus:
        return OperationStatus.from_dict(self._post('operations/'+segment(operation_id)+'/prepare',operation_id=operation_id))
    def execute(self,operation_id)->OperationStatus:
        return OperationStatus.from_dict(self._post('operations/'+segment(operation_id)+'/execute',operation_id=operation_id))


class PrincipalClient(ReadClient):
    def approval(self,approval_id)->JSON:return self._get('approvals/'+segment(approval_id))
    def pending_approvals(self,*,limit=50,after_approval_id=None)->JSON:
        integer(limit,1,100);return self._get('principal/pending-approvals',limit=limit,after_approval_id=after_approval_id)
    def decide(self,approval_id,*,approve:bool,expected_digest:str,expected_evidence_digest:str|None=None)->JSON:
        if type(approve) is not bool:raise InvalidRequest('boolean_confirmation_required')
        if approve and expected_evidence_digest is not None and not expected_evidence_digest:
            raise InvalidRequest('reviewed_evidence_digest_required')
        return self._post('approvals/'+segment(approval_id)+'/decide',{'approve':approve,
            'expected_digest':expected_digest,'expected_evidence_digest':expected_evidence_digest})
    def revoke(self,approval_id)->JSON:return self._post('approvals/'+segment(approval_id)+'/revoke')
    def evidence(self,operation_id)->JSON:return self._get('operations/'+segment(operation_id)+'/evidence')


class InvestigationReader(ReadClient):
    def cases(self,*,state=None,kind=None,priority=None,limit=50,after_case_id=None)->JSON:
        integer(limit,1,100);return self._get('investigations/cases',state=state,kind=kind,priority=priority,limit=limit,after_case_id=after_case_id)
    def case(self,case_id,*,cutoff_at=None,cutoff_sequence=None)->JSON:
        return self._get('investigations/cases/'+segment(case_id),cutoff_at=cutoff_at,cutoff_sequence=cutoff_sequence)
    def timeline(self,case_id,*,limit=100,offset=0,cutoff_at=None,cutoff_sequence=None)->Timeline:
        integer(limit,1,500);integer(offset,0)
        if offset and (cutoff_at is None or cutoff_sequence is None):raise InvalidRequest('frozen_timeline_cursor_required')
        return self._get('investigations/cases/'+segment(case_id)+'/timeline',limit=limit,offset=offset,cutoff_at=cutoff_at,cutoff_sequence=cutoff_sequence)
    def history(self,case_id)->JSON:return self._get('investigations/cases/'+segment(case_id)+'/history')
    def package(self,case_id,package_id)->JSON:return self._get(f'investigations/cases/{segment(case_id)}/packages/{segment(package_id)}')
    def verify_stored_package(self,case_id,package_id)->JSON:return self._get(f'investigations/cases/{segment(case_id)}/packages/{segment(package_id)}/verify')
    def response_eligibility(self,case_id)->JSON:return self._get(f'investigations/cases/{segment(case_id)}/response-eligibility')


class InvestigatorClient(InvestigationReader):
    def sync(self,*,limit=100,after_operation_id=None)->JSON:
        integer(limit,1,200);return self._post('investigations/sync',limit=limit,after_operation_id=after_operation_id)
    def action(self,case_id,*,expected_version,request_key,action,reason,**fields)->JSON:
        integer(expected_version);identifier(request_key)
        return self._post(f'investigations/cases/{segment(case_id)}/actions',{'expected_version':expected_version,
            'request_key':request_key,'action':action,'reason':reason,**fields})
    def prepare_package(self,case_id,*,expected_version,request_key,cutoff_at=None,cutoff_sequence=None)->JSON:
        integer(expected_version);identifier(request_key)
        return self._post(f'investigations/cases/{segment(case_id)}/packages',expected_version=expected_version,
            request_key=request_key,cutoff_at=cutoff_at,cutoff_sequence=cutoff_sequence)
    def package_action(self,case_id,package_id,**body)->JSON:
        return self._post(f'investigations/cases/{segment(case_id)}/packages/{segment(package_id)}/actions',body)


class PrincipalRecoveryClient(InvestigationReader):
    """Existing explicitly confirmed principal action, not an operator authority grant."""
    def recover(self,case_id,*,operation_id,expected_version,request_key,confirmed:bool,reason)->JSON:
        if confirmed is not True:raise InvalidRequest('explicit_confirmation_required')
        return self._post(f'investigations/cases/{segment(case_id)}/reservation-recovery',
            {'operation_id':identifier(operation_id),'expected_version':integer(expected_version),
             'request_key':identifier(request_key),'confirmed':True,'reason':reason})
