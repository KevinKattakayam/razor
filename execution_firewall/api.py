"""Opt-in localhost development API; every write remains confined to the simulator."""
from __future__ import annotations

import os
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, ConfigDict, StrictBool, StrictStr, ValidationError

from financial_ledger import LedgerError
from authorization.contracts import canonical, parse_json_strict

from .local import FirewallError, LocalFirewall
from .models import PurchaseRequest

router = APIRouter(prefix='/v1/local', tags=['local-simulation'])
basic = HTTPBasic(auto_error=False)


def _fixture_risk(_operation):
    """Explicit local test fixture, never a production ML assessment."""
    return ({'verdict': 'pass', 'risk_score': 0.01, 'evidence': {}}, {'verdict': 'clear'})


@lru_cache(maxsize=4)
def _service(path: str) -> LocalFirewall:
    return LocalFirewall(path, risk_evaluator=_fixture_risk)


async def local_service(request: Request) -> LocalFirewall:
    if os.getenv('APP_ENV', 'development').lower() in ('production', 'prod'):
        raise HTTPException(404, 'Local simulator unavailable')
    if request.client is None or request.client.host not in ('127.0.0.1', '::1', 'localhost'):
        raise HTTPException(403, 'Local simulator requires loopback access')
    path = os.getenv('RAZOR_LOCAL_FIREWALL_DB')
    if os.getenv('RAZOR_ENABLE_LOCAL_SIMULATION') != '1' or not path:
        raise HTTPException(404, 'Local simulator unavailable')
    return _service(path)


async def local_auth(credentials: HTTPBasicCredentials | None = Depends(basic)) -> tuple[str, str, str]:
    if credentials is None or credentials.username.count('/') != 1:
        raise HTTPException(401, 'Local identity required', headers={'WWW-Authenticate': 'Basic'})
    tenant, subject = credentials.username.split('/', 1)
    if not tenant or not subject:
        raise HTTPException(401, 'Local identity required', headers={'WWW-Authenticate': 'Basic'})
    return tenant, subject, credentials.password


def _call(fn, **kwargs):
    try:
        return fn(**kwargs)
    except (FirewallError, LedgerError) as exc:
        raise HTTPException(403, str(exc)) from exc


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    approve: StrictBool
    expected_digest: StrictStr
    expected_evidence_digest: StrictStr | None = None


@router.post('/contracts/{contract_id}/{revision}/approval-requests')
async def contract_approval_request(contract_id: str, revision: int,
                              auth: tuple[str, str, str] = Depends(local_auth),
                              service: LocalFirewall = Depends(local_service)):
    return {'approval_id': _call(service.request_contract_approval, auth=auth,
                                  contract_id=contract_id, revision=revision)}


@router.post('/operations')
async def propose_operation(request: Request, auth: tuple[str, str, str] = Depends(local_auth),
                      service: LocalFirewall = Depends(local_service)):
    if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json':
        raise HTTPException(415, 'JSON required')
    try:
        purchase = PurchaseRequest.model_validate_json(canonical(parse_json_strict(await request.body())))
    except (ValueError, ValidationError, UnicodeError) as exc:
        raise HTTPException(422, 'Invalid purchase request') from exc
    return _call(service.propose, auth=auth, request=purchase)


@router.post('/operations/{operation_id}/approval-requests')
async def transaction_approval_request(operation_id: str,
                                 auth: tuple[str, str, str] = Depends(local_auth),
                                 service: LocalFirewall = Depends(local_service)):
    return {'approval_id': _call(service.request_transaction_approval, auth=auth, operation_id=operation_id)}


@router.get('/approvals/{approval_id}')
async def inspect_approval(approval_id: str, auth: tuple[str, str, str] = Depends(local_auth),
                     service: LocalFirewall = Depends(local_service)):
    return _call(service.inspect_approval, auth=auth, approval_id=approval_id)


@router.post('/approvals/{approval_id}/decide')
async def decide_approval(approval_id: str, decision: ApprovalDecision,
                    auth: tuple[str, str, str] = Depends(local_auth),
                    service: LocalFirewall = Depends(local_service)):
    return _call(service.decide_approval, auth=auth, approval_id=approval_id,
                 approve=decision.approve, expected_digest=decision.expected_digest,
                 expected_evidence_digest=decision.expected_evidence_digest)


@router.post('/approvals/{approval_id}/revoke')
async def revoke_approval(approval_id: str, auth: tuple[str, str, str] = Depends(local_auth),
                    service: LocalFirewall = Depends(local_service)):
    _call(service.revoke_approval, auth=auth, approval_id=approval_id)
    return {'state': 'revoked'}


@router.post('/operations/{operation_id}/prepare')
async def prepare_operation(operation_id: str, auth: tuple[str, str, str] = Depends(local_auth),
                      service: LocalFirewall = Depends(local_service)):
    return _call(service.prepare, auth=auth, operation_id=operation_id)


@router.post('/operations/{operation_id}/execute')
async def execute_operation(operation_id: str, auth: tuple[str, str, str] = Depends(local_auth),
                      service: LocalFirewall = Depends(local_service)):
    return _call(service.execute, auth=auth, operation_id=operation_id)


@router.get('/operations/{operation_id}')
async def inspect_operation(operation_id: str, auth: tuple[str, str, str] = Depends(local_auth),
                      service: LocalFirewall = Depends(local_service)):
    return _call(service.inspect, auth=auth, operation_id=operation_id)
