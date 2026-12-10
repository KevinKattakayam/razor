"""Loopback development API with scoped local investigator credentials."""
import os
from datetime import datetime
from fastapi import APIRouter,Depends,HTTPException,Query,Request
from execution_firewall.api import local_auth,local_service
from execution_firewall.local import FirewallError
from .service import Investigations,InvestigationError,InvestigationConflict
from .models import (ActionRequest,PackageAction,RecoveryRequest,OpenCaseRequest,
    CaseListResponse,CaseDetailResponse,TimelineResponse)
from .codec import encode

router=APIRouter(prefix='/v1/local/investigations',tags=['financial-investigations'])


async def service(request:Request):
    if os.getenv('APP_ENV','development').lower() in ('prod','production'):
        raise HTTPException(404,'Local investigations unavailable')
    if request.client is None or request.client.host not in ('127.0.0.1','::1','localhost'):
        raise HTTPException(403,'Local investigations require loopback access')
    gateway=getattr(request.app.state,'investigation_gateway',None)
    if gateway is None:gateway=await local_service(request)
    return gateway.investigations


def call(fn,**kwargs):
    try:return fn(**kwargs)
    except FirewallError as exc:
        raise HTTPException(401,'Local identity authentication failed') from exc
    except InvestigationConflict as exc:raise HTTPException(409,str(exc)) from exc
    except InvestigationError as exc:
        code=404 if 'not_found' in str(exc) else 403 if 'permission' in str(exc) else 400
        raise HTTPException(code,str(exc)) from exc
    except ValueError as exc:raise HTTPException(400,str(exc)) from exc


@router.post('/sync')
async def sync(limit:int=Query(100,ge=1,le=200),after_operation_id:str|None=Query(None,max_length=128),
         auth=Depends(local_auth),svc=Depends(service)):
    return call(svc.sync,auth=auth,limit=limit,after_operation_id=after_operation_id)


@router.get('/cases',response_model=CaseListResponse)
async def cases(state:str|None=None,kind:str|None=None,priority:str|None=None,
          limit:int=Query(50,ge=1,le=100),after_case_id:str|None=Query(None,max_length=128),
          auth=Depends(local_auth),svc=Depends(service)):
    return CaseListResponse.model_validate_json(encode(call(svc.list_cases,auth=auth,state=state,kind=kind,priority=priority,limit=limit,after_case_id=after_case_id)))


@router.get('/cases/{case_id}',response_model=CaseDetailResponse)
async def detail(case_id:str,cutoff_at:datetime|None=None,cutoff_sequence:int|None=Query(None,ge=0),auth=Depends(local_auth),svc=Depends(service)):
    return CaseDetailResponse.model_validate_json(encode(call(svc.detail,auth=auth,case_id=case_id,cutoff_at=cutoff_at,cutoff_sequence=cutoff_sequence)))


@router.get('/cases/{case_id}/timeline',response_model=TimelineResponse)
async def timeline(case_id:str,cutoff_at:datetime|None=None,cutoff_sequence:int|None=Query(None,ge=0),
             limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),auth=Depends(local_auth),svc=Depends(service)):
    return TimelineResponse.model_validate_json(encode(call(svc.timeline,auth=auth,case_id=case_id,cutoff_at=cutoff_at,cutoff_sequence=cutoff_sequence,
        limit=limit,after_evidence_id=offset)))


@router.get('/cases/{case_id}/history')
async def history(case_id:str,auth=Depends(local_auth),svc=Depends(service)):
    return call(svc.history,auth=auth,case_id=case_id)


@router.post('/cases/{case_id}/actions')
async def action(case_id:str,body:ActionRequest,auth=Depends(local_auth),svc=Depends(service)):
    return call(svc.action,auth=auth,case_id=case_id,request=body)


@router.get('/cases/{case_id}/response-eligibility')
async def eligibility(case_id:str,auth=Depends(local_auth),svc=Depends(service)):
    return call(svc.response_eligibility,auth=auth,case_id=case_id)


@router.post('/cases/{case_id}/reservation-recovery')
async def recovery(case_id:str,body:RecoveryRequest,auth=Depends(local_auth),svc=Depends(service)):
    return call(svc.recover_reservation,auth=auth,case_id=case_id,request=body)


@router.post('/cases/{case_id}/packages')
async def prepare(case_id:str,expected_version:int=Query(...,ge=1),request_key:str=Query(...,min_length=1,max_length=128),
            cutoff_at:datetime|None=None,cutoff_sequence:int|None=Query(None,ge=0),auth=Depends(local_auth),svc=Depends(service)):
    return call(svc.prepare_package,auth=auth,case_id=case_id,expected_version=expected_version,request_key=request_key,
        cutoff_at=cutoff_at,cutoff_sequence=cutoff_sequence)


@router.get('/cases/{case_id}/packages/{package_id}')
async def package(case_id:str,package_id:str,auth=Depends(local_auth),svc=Depends(service)):
    return call(svc.package,auth=auth,case_id=case_id,package_id=package_id)


@router.post('/cases/{case_id}/packages/{package_id}/actions')
async def package_action(case_id:str,package_id:str,body:PackageAction,auth=Depends(local_auth),svc=Depends(service)):
    return call(svc.package_action,auth=auth,case_id=case_id,package_id=package_id,request=body)


@router.post('/cases')
async def open_case(body:OpenCaseRequest,auth=Depends(local_auth),svc=Depends(service)):
    return call(svc.open_case,auth=auth,request=body)


@router.get('/cases/{case_id}/packages/{package_id}/verify')
async def verify_package(case_id:str,package_id:str,auth=Depends(local_auth),svc=Depends(service)):
    return call(svc.verify_stored_package,auth=auth,case_id=case_id,package_id=package_id)
