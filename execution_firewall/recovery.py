"""Bounded authenticated recovery; elapsed time alone never proves nondispatch."""
from datetime import datetime
from .local import FirewallError
from .models import parse_operation
from authorization.contracts import utc


def recover_undispatched(fw, *, auth, limit=100, cancel_operation_id=None, after_operation_id=None):
    actor=fw._actor(auth,'principal')
    if type(limit) is not int or not 1<=limit<=500: raise FirewallError('invalid_recovery_limit')
    if after_operation_id is not None and (not isinstance(after_operation_id,str) or not 1<=len(after_operation_id)<=128):
        raise FirewallError('invalid_recovery_cursor')
    results=[]
    with fw._db() as db:
        db.execute('BEGIN IMMEDIATE')
        rows=db.execute('''SELECT * FROM local_operations WHERE tenant=? AND principal=?
            AND state IN ('PROPOSED','PREPARED') AND (? IS NULL OR operation_id=?)
            AND (? IS NULL OR operation_id>?) ORDER BY operation_id LIMIT ?''',
            (actor.tenant,actor.subject,cancel_operation_id,cancel_operation_id,after_operation_id,after_operation_id,limit)).fetchall()
        for row in rows:
            op=parse_operation(row['operation_json'])
            # Inconsistent persisted identity is not proof of safe cancellation.
            if op.digest()!=row['digest'] or (op.tenant_id,op.principal_id)!=(actor.tenant,actor.subject):
                results.append({'operation_id':row['operation_id'],'result':'retained_inconsistent_identity'}); continue
            permit=db.execute('SELECT 1 FROM local_permits WHERE tenant=? AND operation_id=?',
                (actor.tenant,op.operation_id)).fetchone()
            provider=db.execute('SELECT 1 FROM simulated_provider_ops WHERE tenant=? AND provider_ref=?',
                (actor.tenant,fw._provider_ref(actor.tenant,op.operation_id))).fetchone()
            if row['permit_id'] or permit or provider:
                results.append({'operation_id':op.operation_id,'result':'retained_possible_dispatch'}); continue
            reservation=db.execute('SELECT * FROM financial_reservations WHERE tenant=? AND operation_id=?',
                (actor.tenant,op.operation_id)).fetchone()
            if row['reservation_id'] is not None and (reservation is None or row['reservation_id']!=reservation['reservation_id']):
                results.append({'operation_id':op.operation_id,'result':'retained_reservation_reference_mismatch'}); continue
            if reservation and (reservation['state']!='RESERVED' or reservation['provider_ref'] is not None
                or reservation['transaction_digest']!=op.digest() or reservation['principal']!=actor.subject
                or reservation['authorization_digest']!=op.contract_digest):
                results.append({'operation_id':op.operation_id,'result':'retained_reservation_requires_reconciliation'}); continue
            if cancel_operation_id is None and row['approval_id'] is None and reservation is None and utc(fw.clock())<op.expires_at:
                results.append({'operation_id':op.operation_id,'result':'retained_awaiting_approval'}); continue
            reason='PRINCIPAL_CANCELLED_UNDISPATCHED' if cancel_operation_id else None
            if reason is None:
                try:
                    if utc(fw.clock())>=op.expires_at: raise FirewallError('operation_expired')
                    fw._contract(db,tenant=actor.tenant,contract_id=op.contract_id,revision=op.contract_revision)
                    fw._require_scope(op)
                    for kind in ('contract','transaction'):
                        fw._approval(db,kind=kind,tenant=op.tenant_id,principal=op.principal_id,agent=op.agent_id,
                            contract_id=op.contract_id,revision=op.contract_revision,contract_digest=op.contract_digest,
                            operation_digest=op.digest() if kind=='transaction' else None)
                    fw._require_current_quote(db,row,op)
                    fw.evidence.verify(db,op,'approval',row['approval_id'])
                    if reservation and utc(fw.clock())>=datetime.fromisoformat(reservation['expires_at']):
                        raise FirewallError('reservation_expired')
                except (FirewallError, ValueError) as exc:
                    reason='UNDISPATCHED_INELIGIBLE:'+str(exc)[:160]
            if reason is None:
                results.append({'operation_id':op.operation_id,'result':'retained_eligible'}); continue
            # All executable permits are consumed at creation. Absence above proves no
            # outstanding or consumed permit. The writer lock excludes new authorization.
            if reservation:
                fw.ledger.transition_in_transaction(db,tenant=actor.tenant,
                    reservation_id=reservation['reservation_id'],target='RELEASED')
            db.execute("UPDATE local_approvals SET state='revoked' WHERE approval_id=? AND state IN ('pending','approved')",(row['approval_id'],))
            db.execute("UPDATE local_operations SET state='CANCELLED',reason=?,reservation_id=COALESCE(reservation_id,?) WHERE tenant=? AND operation_id=?",
                (reason,reservation['reservation_id'] if reservation else None,actor.tenant,op.operation_id))
            db.execute('INSERT INTO local_recovery_events VALUES (?,?,?,?)',
                (actor.tenant,op.operation_id,reason,utc(fw.clock()).isoformat()))
            fw.events.append(db,event_type='operation_recovered',tenant=actor.tenant,principal=actor.subject,
                agent=op.agent_id,contract_id=op.contract_id,revision=op.contract_revision,operation_id=op.operation_id,
                payload={'reason':reason,'reservation_id':reservation['reservation_id'] if reservation else None,
                         'dispatch_never_authorized':True})
            results.append({'operation_id':op.operation_id,'result':'released','reason':reason})
    return results
