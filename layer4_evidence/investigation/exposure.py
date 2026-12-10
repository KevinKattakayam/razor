"""Exclusive reservation buckets, with non-additive historical annotations."""
import json


def exposure(rows):
    reservations={};histories={};operations={};denied=set();provider_reservations=set();reversed_by_reservation={};reconciled=set()
    for row in rows:
        data=json.loads(row['document']);kind=row['kind']
        if kind=='operation':operations[row['operation_id']]=data['operation']
        elif kind=='reservation':reservations[data['reservation_id']]=data
        elif kind=='financial_history':
            rid=data['reservation_id']
            if data.get('after_state') and (rid not in histories or data['sequence']>histories[rid]['sequence']):histories[rid]=data
        elif kind=='journal' and data['event_type']=='policy_denied':denied.add(row['operation_id'])
        elif kind=='native_rejection':denied.add(row['operation_id'])
        elif kind=='provider_dispatch':provider_reservations.add(data['reservation_id'])
        elif kind=='provider_adjustment':reversed_by_reservation[row['operation_id']]=max(reversed_by_reservation.get(row['operation_id'],0),data['amount_minor'])
        elif kind=='reconciliation':reconciled.add(data['reservation_id'])
    currencies={}
    def group(currency):
        return currencies.setdefault(currency,{k:0 for k in ('known_attempted_minor','known_denied_before_dispatch_minor',
            'reserved_minor','uncertain_minor','committed_local_simulated_minor','committed_offline_provider_minor',
            'definitively_failed_minor','released_minor','dispatch_authorized_minor','reversal_observed_minor','reconciled_minor','unresolved_minor')})
    for op_id,op in operations.items():
        group(op['currency'])['known_attempted_minor']+=op['total_minor']
    for rid,r in reservations.items():
        g=group(r['currency']);amount=r['amount'];state=histories.get(rid,{}).get('after_state')
        if type(amount) is not int or amount<1:raise ValueError('invalid_authoritative_financial_amount')
        if r['operation_id'] in operations:
            op=operations[r['operation_id']]
            if op['currency']!=r['currency'] or op['total_minor']!=amount:raise ValueError('case_financial_identity_or_currency_mismatch')
        if state=='RESERVED':g['reserved_minor']+=amount
        elif state in ('DISPATCH_PENDING','DISPATCHED','OUTCOME_UNKNOWN'):g['uncertain_minor']+=amount
        elif state=='COMMITTED':g['committed_offline_provider_minor' if rid in provider_reservations else 'committed_local_simulated_minor']+=amount
        elif state=='FAILED':g['definitively_failed_minor']+=amount
        elif state in ('RELEASED','CANCELLED','EXPIRED'):g['released_minor']+=amount
        else:g['unresolved_minor']+=amount
        if state in ('DISPATCH_PENDING','DISPATCHED','OUTCOME_UNKNOWN','COMMITTED','FAILED'):g['dispatch_authorized_minor']+=amount
        if rid in reconciled:g['reconciled_minor']+=amount
        if r['operation_id'] in reversed_by_reservation:g['reversal_observed_minor']+=reversed_by_reservation[r['operation_id']]
    for op_id in denied:
        if op_id in operations:
            # Only count denied amount where no persisted permit is visible at cutoff.
            has_permit=any(r['kind']=='permit' and r['operation_id']==op_id for r in rows)
            if not has_permit:group(operations[op_id]['currency'])['known_denied_before_dispatch_minor']+=operations[op_id]['total_minor']
    for g in currencies.values():g['outstanding_minor']=g['reserved_minor']+g['uncertain_minor']+g['unresolved_minor']
    return {'schema_version':'razor-case-exposure-v1','currencies':currencies,
        'unknown_denied_attempt_amounts':len(denied-set(operations)),
        'financial_records_available':bool(reservations),
        'non_additive_fields':['known_attempted_minor','known_denied_before_dispatch_minor','dispatch_authorized_minor','reversal_observed_minor','reconciled_minor'],
        'limitations':['Denied attempts are not losses. Reversals do not restore authority.',
            'One current state per unique reservation; currencies are never combined.',
            'Absent reservation/history is unavailable, not proof of zero financial effects.']}
