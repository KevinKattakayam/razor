"""One validated origin. No redirects, proxies, TLS bypass, or automatic write retries."""
import base64
import http.client
import json
import math
import socket
import ssl
import time
from urllib.parse import urlsplit
from .errors import *

MAX_RESPONSE=2_000_000
REASONS={
    'operation_id_content_conflict','approval_digest_changed','approval_evidence_digest_changed',
    'transaction_approval_missing_or_expired','contract_approval_missing_or_expired',
    'approval_role_required','role_not_permitted','operation_access_denied','approval_access_denied',
    'case_not_found','investigation_permission_denied','case_version_conflict',
    'beneficiary_destination_changed','invoice_revision_or_facts_changed','invoice_already_allocated_or_settled',
    'native_financial_record_ineligible','native_source_revision_changed','contract_inactive_or_stale',
    'banking_authority_required','native_financial_record_missing','invalid_invoice_payment_request',
    'identity_authentication_failed','invalid_credentials','permission_denied','authentication_failed','role_denied','authorization_restrictive',
}


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()


def decode(raw):
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result:raise ValueError('duplicate_key')
            result[k]=v
        return result
    data=json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
    if not isinstance(data,dict):raise ValueError('not_object')
    def exact(value,key=''):
        if isinstance(value,dict):
            for k,v in value.items():exact(v,k)
        elif isinstance(value,list):
            for v in value:exact(v,key)
        elif (key.endswith('_minor') or key in ('amount_minor','total_minor')) and value is not None:
            if type(value) is not int:raise ValueError('inexact_financial_amount')
    exact(data)
    return data


class Transport:
    def __init__(self,base_url,credentials,*,allow_local_http=False,connect_timeout=3.0,response_timeout=10.0,
                 max_response_bytes=MAX_RESPONSE,read_retries=0):
        if type(base_url) is not str or any(ord(c)<32 for c in base_url):raise InvalidRequest('invalid_base_url')
        try:url=urlsplit(base_url);port=url.port
        except (ValueError,TypeError):raise InvalidRequest('invalid_base_url') from None
        if port is not None and not 1<=port<=65535:raise InvalidRequest('invalid_port')
        if url.scheme not in ('http','https') or not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in ('','/'):
            raise InvalidRequest('invalid_base_url')
        if url.scheme=='http' and (not allow_local_http or url.hostname not in ('127.0.0.1','::1')):
            raise InvalidRequest('https_required')
        if any(type(x) not in (int,float) or not math.isfinite(x) or x<=0 or x>120 for x in (connect_timeout,response_timeout)):
            raise InvalidRequest('invalid_timeout')
        if type(max_response_bytes) is not int or not 1024<=max_response_bytes<=MAX_RESPONSE:
            raise InvalidRequest('invalid_response_limit')
        if type(read_retries) is not int or not 0<=read_retries<=2:raise InvalidRequest('invalid_retry_limit')
        self._scheme=url.scheme;self._host=url.hostname;self._port=port
        self._authorization='Basic '+base64.b64encode(f'{credentials.tenant}/{credentials.subject}:{credentials.secret}'.encode()).decode()
        self._connect_timeout=connect_timeout;self._response_timeout=response_timeout
        self._limit=max_response_bytes;self._read_retries=read_retries
    def __repr__(self):return '<RazorTransport credentials=REDACTED>'
    def request(self,method,path,body=None,operation_id=None):
        if (not path.startswith('/v1/local/') and path!='/health') or path.startswith('//') or any(c in path for c in ('\r','\n','#')):
            raise InvalidRequest('invalid_api_path')
        payload=canonical(body) if body is not None else None
        if payload is not None and len(payload)>65536:raise InvalidRequest('request_too_large')
        for attempt in range(1+(self._read_retries if method=='GET' else 0)):
            try:return self._once(method,path,payload,operation_id)
            except TransportUncertain:
                if method!='GET' or attempt>=self._read_retries:raise
                time.sleep(0.05*(2**attempt))
    def _once(self,method,path,payload,operation_id):
        cls=http.client.HTTPSConnection if self._scheme=='https' else http.client.HTTPConnection
        options={'timeout':self._connect_timeout}
        if self._scheme=='https':options['context']=ssl.create_default_context()
        connection=cls(self._host,self._port,**options)
        try:
            connection.connect()
            connection.sock.settimeout(self._response_timeout)
            headers={'Content-Type':'application/json','Accept':'application/json','Accept-Encoding':'identity'}
            if path!='/health':headers['Authorization']=self._authorization
            connection.request(method,path,body=payload,headers=headers)
            response=connection.getresponse()
            if 300<=response.status<400:raise PermissionDenied('redirect_rejected',status=response.status)
            raw=response.read(self._limit+1)
            if len(raw)>self._limit:raise MalformedResponse('response_too_large',uncertain=method!='GET',operation_id=operation_id)
            try:data=decode(raw)
            except (ValueError,UnicodeError,RecursionError):
                if not 200<=response.status<300:self._error(response.status,{},operation_id)
                raise MalformedResponse('malformed_response',uncertain=method!='GET',operation_id=operation_id) from None
            if not 200<=response.status<300:self._error(response.status,data,operation_id)
            if response.getheader('Content-Type','').split(';')[0].lower()!='application/json':
                raise MalformedResponse('unexpected_content_type',uncertain=method!='GET',operation_id=operation_id)
            return data
        except (OSError,http.client.HTTPException):
            raise TransportUncertain('transport_unavailable_or_timeout',operation_id=operation_id,uncertain=method!='GET') from None
        finally:connection.close()
    def _error(self,status,data,operation_id):
        detail=data.get('detail')
        candidate=detail.split(':',1)[0] if type(detail) is str else None
        reason=candidate if candidate in REASONS else None
        cls=PermissionDenied if status==403 else AuthenticationError if status==401 else IdempotencyConflict if status==409 else RateLimited if status==429 else ServiceUnavailable if status>=500 else InvalidRequest
        if reason:
            if reason=='authentication_failed':cls=AuthenticationError
            elif reason=='authorization_restrictive':cls=PolicyDenied
            elif 'conflict' in reason:cls=IdempotencyConflict
            elif 'approval_missing' in reason:cls=ApprovalRequired
            elif any(x in reason for x in ('changed','revision','ineligible','stale')):cls=StaleEvidence
            elif any(x in reason for x in ('authority','already_allocated','scope')):cls=PolicyDenied
        raise cls(cls.__name__,status=status,reason_code=reason,operation_id=operation_id,uncertain=status>=500) from None
