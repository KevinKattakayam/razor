"""Additive v1 development integration reads and native proposal; no new authority."""
import json
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, StrictStr, StrictBool
from authorization.contracts import canonical, parse_json_strict
from .api import local_auth, local_service, _call
from .banking_models import InvoicePaymentRequest
from .banking_models import InvoiceRecord
from .local import FirewallError
from authorization.banking import BankingContract
from authorization import IntentContractV2
from .evidence import FinancialRecord, digest as record_digest

router = APIRouter(prefix='/v1/local', tags=['developer-integration'])
CAPABILITIES = {
    'schema_version': 'razor-developer-capabilities-v1',
    'environment': 'LOCAL_SIMULATOR',
    'supported_operations': ['PURCHASE', 'SUPPLIER_INVOICE_PAYMENT'],
    'unsupported_operations': ['BENEFICIARY_TRANSFER','UTILITY_BILL_PAYMENT','CORPORATE_EXPENSE','EMPLOYEE_REIMBURSEMENT'],
    'external_execution_enabled': False, 'external_submission_enabled': False,
    'trusted_source_api': 'not_exposed', 'operator_reconciliation_api': 'not_exposed',
    'authentication': 'scoped_local_development_basic',
    'advisory_creates_authority': False,
}


def actor(service, auth, roles):
    try:
        who = service.identities.authenticate(tenant=auth[0], subject=auth[1], secret=auth[2])
    except FirewallError:
        raise HTTPException(401, 'identity_authentication_failed') from None
    if who.role not in roles:
        raise HTTPException(403, 'role_not_permitted')
    return who


@router.get('/agent/proposal-options')
async def proposal_options(auth=Depends(local_auth), service=Depends(local_service)):
    """Bounded scoped read of local trusted choices; proposal still revalidates all facts."""
    who = actor(service, auth, ('agent',))
    contracts = []
    with service._db() as db:
        heads = db.execute('''SELECT contract_id,revision FROM contract_heads
            WHERE tenant=? ORDER BY contract_id LIMIT 101''', (who.tenant,)).fetchall()
        if len(heads) > 100:
            raise HTTPException(409, 'contract_options_limit_requires_pagination')
        for head in heads:
            try:
                contract = service._contract(db, tenant=who.tenant,
                    contract_id=head['contract_id'], revision=head['revision'])
            except FirewallError:
                continue
            if (contract.principal_id, contract.agent_id) != (who.principal, who.subject):
                continue
            contracts.append({'contract_id': contract.contract_id, 'revision': contract.revision,
                'schema_version': contract.schema_version, 'objective': contract.objective,
                'currency': contract.currency, 'max_amount_minor': contract.max_amount_minor,
                'expires_at': contract.expires_at.isoformat(),
                'allowed_operation_types': list(contract.allowed_operation_types) if isinstance(contract, BankingContract) else ['PURCHASE']})
        rows = db.execute('''SELECT f.record_id,f.document FROM financial_records f
            WHERE f.tenant=? AND f.principal=? AND f.kind='supplier_invoice'
              AND f.revision=(SELECT max(x.revision) FROM financial_records x
                  WHERE x.tenant=f.tenant AND x.principal=f.principal AND x.kind=f.kind AND x.record_id=f.record_id)
            ORDER BY f.record_id LIMIT 101''', (who.tenant, who.principal)).fetchall()
        if len(rows) > 100:
            raise HTTPException(409, 'invoice_options_limit_requires_pagination')
        invoices = []
        for row in rows:
            try:
                invoice = InvoiceRecord.model_validate_json(row['document'])
                service.banking.source(db, who.tenant, who.principal, 'supplier_invoice', invoice.record_id)
                beneficiary_meta, beneficiary = service.banking.source(db, who.tenant, who.principal,
                    'financial_beneficiary', invoice.beneficiary_id)
            except (FirewallError, ValueError):
                continue
            if beneficiary.supplier_id != invoice.supplier_id:
                continue
            allocation = service.banking.allocations(db, who.tenant, who.principal, invoice.record_id)
            if any(service.ledger.OBLIGATION.get(r['state']) for r in allocation):
                continue
            matching = []
            for item in contracts:
                if item['schema_version'] != 'razor-banking-authority-v3':
                    continue
                contract = service._contract(db, tenant=who.tenant,
                    contract_id=item['contract_id'], revision=item['revision'])
                if (invoice.record_id in contract.allowed_obligations and
                    invoice.supplier_id in contract.allowed_suppliers and
                    invoice.purpose in contract.approved_purposes and
                    any(d.beneficiary_id == invoice.beneficiary_id and
                        d.destination_ref == beneficiary.destination_ref and
                        d.destination_revision == beneficiary_meta['revision'] for d in contract.allowed_destinations)):
                    matching.append({'contract_id': item['contract_id'], 'revision': item['revision']})
            if matching:
                invoices.append({'obligation_id': invoice.record_id, 'invoice_ref': invoice.invoice_ref,
                    'supplier_id': invoice.supplier_id, 'beneficiary_id': invoice.beneficiary_id,
                    'destination_ref': beneficiary.destination_ref,
                    'amount_minor': invoice.amount_minor, 'currency': invoice.currency,
                    'purpose': invoice.purpose, 'matching_contracts': matching})
    return {'schema_version': 'razor-local-proposal-options-v1', 'contracts': contracts,
        'invoices': invoices, 'source': 'LOCAL_TRUSTED_FIXTURE', 'eligible_at_read_only': True,
        'limitation': 'The financial kernel rechecks scope, source revision, allocation and approval when proposing or dispatching.'}


@router.get('/agent/catalog-options')
async def catalog_options(auth=Depends(local_auth), service=Depends(local_service)):
    """Read only exact signed-product/catalog/obligation matches for this agent."""
    who = actor(service, auth, ('agent',))
    now = service.clock()
    options = []
    with service._db() as db:
        heads = db.execute('SELECT contract_id,revision FROM contract_heads WHERE tenant=? ORDER BY contract_id LIMIT 101',
            (who.tenant,)).fetchall()
        if len(heads) > 100:
            raise HTTPException(409, 'catalog_contract_limit_requires_pagination')
        obligations = db.execute('''SELECT f.* FROM financial_records f WHERE f.tenant=? AND f.principal=?
            AND f.kind='purchase_obligation' AND f.revision=(SELECT max(x.revision) FROM financial_records x
                WHERE x.tenant=f.tenant AND x.principal=f.principal AND x.kind=f.kind AND x.record_id=f.record_id)
            ORDER BY f.record_id LIMIT 101''', (who.tenant, who.principal)).fetchall()
        if len(obligations) > 100:
            raise HTTPException(409, 'catalog_obligation_limit_requires_pagination')
        for head in heads:
            try:
                contract = service._contract(db, tenant=who.tenant,
                    contract_id=head['contract_id'], revision=head['revision'])
            except FirewallError:
                continue
            if not isinstance(contract, IntentContractV2) or (contract.principal_id, contract.agent_id) != (who.principal, who.subject):
                continue
            if 'payment' not in contract.allowed_actions or 'payment' in contract.prohibited_actions:
                continue
            permitted = set(contract.allowed_products) | {sub.substitute for sub in contract.substitutions}
            for limit in contract.product_limits:
                product = limit.product
                if product not in permitted or product in contract.prohibited_products or product.merchant_id not in contract.allowed_merchants:
                    continue
                merchant = db.execute('''SELECT * FROM local_merchants WHERE tenant=? AND merchant=? AND active=1''',
                    (who.tenant, product.merchant_id)).fetchone()
                catalog = db.execute('''SELECT * FROM local_products WHERE tenant=? AND merchant=? AND sku=? AND active=1''',
                    (who.tenant, product.merchant_id, product.sku)).fetchone()
                if not merchant or not catalog or merchant['currency'] != contract.currency:
                    continue
                if merchant['beneficiary'] not in contract.allowed_beneficiaries or catalog['category'] not in contract.allowed_categories or catalog['category'] in contract.prohibited_categories:
                    continue
                price = catalog['price_minor']
                if price > limit.max_unit_price_minor:
                    continue
                source = db.execute('''SELECT * FROM financial_records WHERE tenant=? AND principal=? AND kind='beneficiary'
                    AND record_id=? ORDER BY revision DESC LIMIT 1''',
                    (who.tenant, who.principal, merchant['beneficiary'])).fetchone()
                if source is None:
                    continue
                try:
                    beneficiary = FinancialRecord.model_validate_json(source['document'])
                    if (record_digest(beneficiary.model_dump(mode='json')) != source['digest'] or
                        beneficiary.status != 'eligible' or beneficiary.valid_until <= now or
                        beneficiary.beneficiary_id != merchant['beneficiary'] or
                        datetime.fromisoformat(source['available_at']) > now):
                        continue
                except (ValueError, TypeError):
                    continue
                for row in obligations:
                    try:
                        obligation = FinancialRecord.model_validate_json(row['document'])
                        if (record_digest(obligation.model_dump(mode='json')) != row['digest'] or
                            obligation.status != 'eligible' or obligation.valid_until <= now or
                            datetime.fromisoformat(row['available_at']) > now):
                            continue
                    except (ValueError, TypeError):
                        continue
                    if (obligation.record_id != obligation.operation_id or obligation.beneficiary_id != merchant['beneficiary'] or
                        obligation.currency != contract.currency or obligation.purpose != contract.objective or
                        obligation.amount_minor % price):
                        continue
                    quantity = obligation.amount_minor // price
                    if (not 1 <= quantity <= limit.max_per_operation or quantity > limit.max_cumulative or
                        obligation.amount_minor > contract.max_amount_minor or
                        db.execute('SELECT 1 FROM local_operations WHERE tenant=? AND operation_id=?',
                            (who.tenant, obligation.operation_id)).fetchone()):
                        continue
                    options.append({'contract_id': contract.contract_id, 'revision': contract.revision,
                        'operation_id': obligation.operation_id, 'merchant_id': product.merchant_id,
                        'sku': product.sku, 'category': catalog['category'], 'unit_price_minor': price,
                        'quantity': quantity, 'total_minor': obligation.amount_minor,
                        'currency': contract.currency, 'beneficiary_id': merchant['beneficiary'],
                        'purpose': contract.objective, 'product_revision': catalog['revision'],
                        'obligation_revision': row['revision']})
                    if len(options) > 100:
                        raise HTTPException(409, 'catalog_options_limit_requires_pagination')
    return {'schema_version': 'razor-local-catalog-options-v1', 'source': 'LOCAL_TRUSTED_FIXTURE',
        'options': options, 'limitation': 'Prices, permission, quantity, evidence and budget are rechecked by the financial kernel at proposal and dispatch.'}


@router.get('/capabilities')
async def capabilities(auth=Depends(local_auth), service=Depends(local_service)):
    who=actor(service,auth,('agent','principal','investigator','admin','financial_source'))
    return {**CAPABILITIES, 'authenticated_role':who.role}


@router.post('/invoice-payments',openapi_extra={'requestBody':{'required':True,'content':{'application/json':{'schema':InvoicePaymentRequest.model_json_schema()}}}})
async def invoice(request:Request,auth=Depends(local_auth),service=Depends(local_service)):
    actor(service,auth,('agent',))
    if request.headers.get('content-type','').split(';')[0].strip().lower()!='application/json':
        raise HTTPException(415,'json_required')
    raw=bytearray()
    async for part in request.stream():
        raw.extend(part)
        if len(raw)>16384:raise HTTPException(413,'request_too_large')
    raw=bytes(raw)
    try:proposal=InvoicePaymentRequest.model_validate_json(canonical(parse_json_strict(raw)))
    except ValueError:raise HTTPException(422,'invalid_invoice_payment_request') from None
    return _call(service.propose_invoice,auth=auth,request=proposal)


@router.get('/agent/approvals/{approval_id}')
async def approval_status(approval_id:str,auth=Depends(local_auth),service=Depends(local_service)):
    return _call(service.inspect_approval_for_agent,auth=auth,approval_id=approval_id)


@router.get('/operations/{operation_id}/assessment')
async def assessment(operation_id:str,auth=Depends(local_auth),service=Depends(local_service)):
    status=_call(service.inspect,auth=auth,operation_id=operation_id)
    native=status.get('intelligence')
    risk=status.get('analytical_risk_disposition','not_evaluated_or_unavailable')
    return {'schema_version':'razor-operation-assessment-v1','operation_id':operation_id,
        'operation_digest':status['operation_digest'], 'advisory_only':True,
        'execution_authorized':False,'neural_inference_requested':False,
        'availability':('AVAILABLE_DESCRIPTIVE_OBSERVATIONS' if native else
            'AVAILABLE_SAVED_KERNEL_RISK' if risk!='not_evaluated_or_unavailable' else 'NOT_EVALUATED_OR_UNAVAILABLE'),
        'observations':native, 'risk_disposition':status.get('analytical_risk_disposition','not_evaluated_or_unavailable'),
        'limitation':'Observations and any proceed candidate do not constitute approval or settlement.'}


@router.get('/operations/{operation_id}/evidence')
async def evidence(operation_id:str,auth=Depends(local_auth),service=Depends(local_service)):
    actor(service,auth,('agent','principal'))
    return _call(service.evidence.export,auth=auth,operation_id=operation_id)


@router.get('/overview/operations')
async def operations(limit:int=Query(50,ge=1,le=100),after_operation_id:str|None=Query(None,max_length=128),
                     auth=Depends(local_auth),service=Depends(local_service)):
    who=actor(service,auth,('agent','principal','investigator'))
    with service._db() as db:
        query='SELECT * FROM local_operations WHERE tenant=? AND principal=? AND operation_id>?'
        args=[who.tenant,who.principal,after_operation_id or '']
        if who.role=='agent':query+=' AND agent=?';args.append(who.subject)
        rows=db.execute(query+' ORDER BY operation_id LIMIT ?',(*args,limit+1)).fetchall()
        items=[]
        for row in rows[:limit]:
            op=json.loads(row['operation_json'])
            reservation=service.ledger.reservation(tenant=who.tenant,reservation_id=row['reservation_id']) if row['reservation_id'] else None
            items.append({'operation_id':row['operation_id'],'operation_digest':row['digest'],
                'operation_type':op.get('operation_type','PURCHASE'),'state':row['state'],
                'amount_minor':op['total_minor'],'currency':op['currency'],
                'contract_id':op['contract_id'],'contract_revision':op['contract_revision'],
                'approval_id':row['approval_id'],'reservation_id':row['reservation_id'],
                'reservation_state':reservation['state'] if reservation else None,'reason':row['reason'],
                'outcome_scope':'LOCAL_SIMULATION_OR_OFFLINE_EMULATOR','actual_external_execution_authorized':False})
    return {'schema_version':'razor-operation-list-v1','operations':items,
        'next_operation_cursor':items[-1]['operation_id'] if len(rows)>limit else None}


@router.get('/principal/pending-approvals')
async def pending(limit:int=Query(50,ge=1,le=100),after_approval_id:str|None=Query(None,max_length=128),
                  auth=Depends(local_auth),service=Depends(local_service)):
    who=actor(service,auth,('principal',))
    with service._db() as db:
        rows=db.execute("SELECT approval_id,kind,contract_id,revision,operation_digest,expires_at FROM local_approvals WHERE tenant=? AND principal=? AND state='pending' AND approval_id>? ORDER BY approval_id LIMIT ?",
            (who.tenant,who.subject,after_approval_id or '',limit+1)).fetchall()
    return {'schema_version':'razor-pending-approvals-v1','approvals':[dict(r) for r in rows[:limit]],
        'next_approval_cursor':rows[limit-1]['approval_id'] if len(rows)>limit else None,
        'limitation':'Pending entries may be expired; approval decision rechecks eligibility.'}
