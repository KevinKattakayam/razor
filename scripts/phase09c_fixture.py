"""Trusted host-only synthetic provisioning and real loopback application harness.

These helpers are not imported by the SDK and expose no HTTP ingestion/signing API.
"""
import contextlib,os,secrets,socket,threading,time
from pathlib import Path
from datetime import datetime,timedelta,timezone
import uvicorn
from fastapi import Request
from authorization import IntentContractV2,ProductIdentity,ProductLimit,sign_contract
from execution_firewall.evidence import FinancialRecord


def provision(root):
    import scripts.demo_native_banking as seed
    # Only newly generated development fixtures use the current server clock.
    previous=seed.NOW;seed.NOW=datetime.now(timezone.utc)
    try:f=seed.fixture(root/'local.sqlite')
    finally:seed.NOW=previous
    now=datetime.now(timezone.utc);f.fw.clock=lambda:datetime.now(timezone.utc)
    f.fw.registry.clock=f.fw.clock;f.fw.ledger.clock=f.fw.clock
    f.investigator=('tenant','investigator',secrets.token_urlsafe(32))
    f.admin=('tenant','administrator',secrets.token_urlsafe(32))
    for auth,role in ((f.investigator,'investigator'),(f.admin,'admin')):
        f.fw.identities.provision(tenant=auth[0],subject=auth[1],role=role,principal='person',secret=auth[2])
    # Require the example's separately authenticated principal to approve contract via REST.
    with f.fw._db() as db:aid=db.execute("SELECT approval_id FROM local_approvals WHERE kind='contract'").fetchone()[0]
    f.fw.revoke_approval(auth=f.principal,approval_id=aid)
    fw=f.fw;fw.catalog.provision_merchant(tenant='tenant',merchant='office-shop',beneficiary='shop-payee')
    fw.catalog.provision_product(tenant='tenant',merchant='office-shop',sku='paper',category='office',price_minor=1000)
    product=ProductIdentity(merchant_id='office-shop',sku='paper')
    c=IntentContractV2(schema_version='razor-intent-v2',contract_id='purchase-budget',revision=1,
        issuer_id='issuer',key_id='key',tenant_id='tenant',principal_id='person',agent_id='agent',audience='razor',
        issued_at=now-timedelta(minutes=1),not_before=now-timedelta(minutes=1),expires_at=now+timedelta(days=1),
        currency='INR',max_amount_minor=1000,max_cumulative_minor=5000,allowed_actions=('payment',),
        allowed_merchants=('office-shop',),allowed_beneficiaries=('shop-payee',),allowed_categories=('office',),
        objective='Buy office paper',allowed_products=(product,),product_limits=(ProductLimit(product=product,
            max_per_operation=1,max_cumulative=5,max_unit_price_minor=1000),))
    fw.registry.register(sign_contract(c,f.key))
    for kind in ('beneficiary','purchase_obligation'):
        fw.evidence.provision(tenant='tenant',principal='person',subject='source',kind=kind)
    fw.evidence.ingest(auth=f.source,record=FinancialRecord(kind='beneficiary',record_id='shop-payee',beneficiary_id='shop-payee',
        destination_ref='synthetic:office-shop',valid_until=now+timedelta(days=1)))
    fw.evidence.enroll(tenant='tenant',merchant='office-shop')
    fw.evidence.ingest(auth=f.source,record=FinancialRecord(kind='purchase_obligation',record_id='purchase-1',operation_id='purchase-1',
        beneficiary_id='shop-payee',amount_minor=1000,purpose=c.objective,valid_until=now+timedelta(days=1)))
    return f


@contextlib.contextmanager
def application(f):
    from execution_firewall import api
    import main
    from platform_security import SlidingWindowRateLimiter
    from execution_firewall.api import local_service
    # Trusted host dependency configuration, not caller-selected gateway or auth bypass.
    async def configured(request:Request):
        if request.client is None or request.client.host not in ('127.0.0.1','::1'):
            from fastapi import HTTPException
            raise HTTPException(403,'loopback_required')
        return f.fw
    previous_gateway=getattr(main.app.state,'investigation_gateway',None)
    main.app.state.investigation_gateway=f.fw
    prior=main.app.dependency_overrides.get(local_service)
    main.app.dependency_overrides[local_service]=configured
    old_read,old_action=main.READ_LIMITER,main.ACTION_LIMITER
    main.READ_LIMITER=SlidingWindowRateLimiter(10000,60);main.ACTION_LIMITER=SlidingWindowRateLimiter(10000,60)
    f.fw.risk_evaluator=api._fixture_risk
    requests=[]
    class Recorder:
        async def __call__(self,scope,receive,send):
            if scope['type']=='http':
                entry={'method':scope['method'],'path':scope['path']};requests.append(entry)
                async def recorded(message):
                    if message['type']=='http.response.start':entry['status']=message['status']
                    await send(message)
                await main.app(scope,receive,recorded)
            else:await main.app(scope,receive,send)
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(Recorder(),log_level='critical',access_log=False,lifespan='off'))
    thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);thread.start()
    try:
        for _ in range(100):
            if server.started:break
            if not thread.is_alive():raise RuntimeError('local_server_start_failed')
            time.sleep(.01)
        else:raise RuntimeError('local_server_start_timeout')
        yield f'http://127.0.0.1:{port}',requests
    finally:
        server.should_exit=True;thread.join(10);sock.close()
        if prior is None:main.app.dependency_overrides.pop(local_service,None)
        else:main.app.dependency_overrides[local_service]=prior
        main.READ_LIMITER,main.ACTION_LIMITER=old_read,old_action
        if previous_gateway is None:del main.app.state.investigation_gateway
        else:main.app.state.investigation_gateway=previous_gateway
