"""Point-in-time, server-derived shadow feature extraction for the local firewall."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .events import _utc

FEATURE_SCHEMA_VERSION = 'razor-trusted-behaviour-v1'
SCHEMA_PATH = Path(__file__).with_name('schema_v1.json')
SCHEMA = json.loads(SCHEMA_PATH.read_text())
FEATURE_NAMES = tuple(x['name'] for x in SCHEMA['features'])
WINDOWS = {'1h': timedelta(hours=1), '24h': timedelta(hours=24), '7d': timedelta(days=7)}
OBLIGATION = {'RESERVED': 'reserved', 'DISPATCH_PENDING': 'uncertain',
              'DISPATCHED': 'uncertain', 'OUTCOME_UNKNOWN': 'uncertain',
              'COMMITTED': 'committed'}


class TrustedFeatureExtractor:
    """Read only the journal as available at a decision cutoff.

    This cannot score the historical LightGBM model. The vector is exploratory
    and never authorizes payment. Online and offline readers use this method.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def _db(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        return db

    def extract(self, *, tenant: str, operation_id: str,
                cutoff_at: datetime | None = None, cutoff_sequence: int | None = None) -> dict:
        """Default cutoff is just before this operation's proposal event.

        Explicit replay cutoffs can be later, but never before the proposal.
        At equal timestamps, a supplied sequence includes only lower sequences;
        without one, events at that timestamp are conservatively excluded.
        """
        if not isinstance(tenant, str) or not isinstance(operation_id, str):
            raise ValueError('invalid feature lookup')
        with self._db() as db:
            db.execute('BEGIN')
            proposal = db.execute('''SELECT * FROM behaviour_events WHERE tenant=? AND operation_id=?
                AND event_type='operation_proposed' ORDER BY sequence LIMIT 1''',
                (tenant, operation_id)).fetchone()
            if proposal is None:
                raise ValueError('authoritative_proposal_event_unavailable')
            if json.loads(proposal['payload_json']).get('operation_type') == 'SUPPLIER_INVOICE_PAYMENT':
                raise ValueError('native_operation_requires_native_observation_schema')
            proposal_time = datetime.fromisoformat(proposal['recorded_at'])
            if cutoff_at is None:
                cutoff = proposal_time
                sequence = proposal['sequence']
            else:
                cutoff = _utc(cutoff_at)
                sequence = cutoff_sequence
                if cutoff < proposal_time or (cutoff == proposal_time and
                    sequence is not None and sequence < proposal['sequence']):
                    raise ValueError('cutoff_precedes_proposal')
            if sequence is not None and (type(sequence) is not int or sequence < 1):
                raise ValueError('invalid_cutoff_sequence')
            if sequence is None:
                rows = db.execute('''SELECT * FROM behaviour_events
                    WHERE tenant=? AND principal=? AND recorded_at<?
                    ORDER BY recorded_at,sequence''',
                    (tenant, proposal['principal'], cutoff.isoformat())).fetchall()
            else:
                rows = db.execute('''SELECT * FROM behaviour_events
                    WHERE tenant=? AND principal=?
                      AND (recorded_at<? OR (recorded_at=? AND sequence<?))
                    ORDER BY recorded_at,sequence''',
                    (tenant, proposal['principal'], cutoff.isoformat(),
                     cutoff.isoformat(), sequence)).fetchall()
            meta = db.execute('SELECT * FROM behaviour_meta WHERE singleton=1').fetchone()
        # Even with a later cutoff, the current operation must not contribute
        # to its own historical attempts, reservation, dispatch or outcome.
        native_ids = {r['operation_id'] for r in rows if r['event_type']=='operation_proposed'
            and json.loads(r['payload_json']).get('operation_type')=='SUPPLIER_INVOICE_PAYMENT'}
        history = [r for r in rows if r['operation_id'] != operation_id and r['operation_id'] not in native_ids]
        values = self._compute(history, json.loads(proposal['payload_json']),
                               proposal['contract_id'], proposal['agent'], cutoff,
                               complete=not bool(meta['prior_history_unavailable']))
        if tuple(values) != FEATURE_NAMES:
            raise AssertionError('feature schema ordering mismatch')
        return {'schema_version': FEATURE_SCHEMA_VERSION, 'features': values,
                'audit': {'cutoff_at': cutoff.isoformat(), 'cutoff_sequence': sequence,
                          'event_count': len(history),
                          'source': 'server_observed_local_journal',
                          'history_complete': not bool(meta['prior_history_unavailable']),
                          'coverage_start_at': meta['coverage_start_at'],
                          'current_proposal_sequence': proposal['sequence'],
                          'model_compatibility': 'historical_layer2_incompatible',
                          'execution_authorized': False}}

    @staticmethod
    def _compute(rows, current, family: str, agent: str, cutoff: datetime, *, complete: bool) -> dict:
        events = []
        for row in rows:
            payload = json.loads(row['payload_json'])
            events.append((row, payload, datetime.fromisoformat(row['recorded_at'])))
        agent_events = [(r,p,t) for r,p,t in events if r['agent'] == agent]
        proposals = [(r, p, t) for r, p, t in agent_events if r['event_type'] == 'operation_proposed']
        retries = [(r, p, t) for r, p, t in agent_events if r['event_type'] == 'operation_retry']
        denials = [(r, p, t) for r, p, t in agent_events if r['event_type'] == 'policy_denied']
        approvals = [(r, p, t) for r, p, t in agent_events if r['event_type'].startswith('approval_')]
        registrations = [(r, p, t) for r, p, t in events
                         if r['event_type'] == 'contract_registered' and r['contract_id'] == family]
        reservations = {}
        for row, payload, at in events:
            typ = row['event_type']
            op = row['operation_id']
            if typ == 'reservation_created':
                reservations[op] = {'amount': payload['amount_minor'],
                                    'currency': payload['currency'],
                                    'products': payload.get('products', []),
                                    'contract_id': row['contract_id'], 'state': 'RESERVED'}
            elif typ in ('reservation_transition', 'simulated_reconciliation') and op in reservations:
                reservations[op]['state'] = payload['state']
        def recent(entry, window):
            return timedelta(0) <= cutoff - entry[2] <= WINDOWS[window]
        def history_value(value):
            return value if complete else None
        current_products = {(p['merchant'], p['sku']) for p in current['products']}
        prior_products = {(p['merchant'], p['sku']) for _, q, _ in proposals
                          for p in q['products']}
        recent7 = [e for e in proposals if recent(e, '7d')]
        prior_amounts = [p['amount_minor'] for _, p, _ in proposals if p['currency'] == current['currency']]
        prior_time = proposals[-1][2] if proposals else None
        account = {'committed': 0, 'reserved': 0, 'uncertain': 0}
        quantity = {'committed': 0, 'reserved': 0, 'uncertain': 0}
        for value in reservations.values():
            if value['contract_id'] != family or value['currency'] != current['currency']:
                continue
            bucket = OBLIGATION.get(value['state'])
            if bucket:
                account[bucket] += value['amount']
                quantity[bucket] += sum(p['quantity'] for p in value['products']
                                        if (p['merchant'], p['sku']) in current_products and p['unit'] == 'each')
        contract = registrations[-1][1] if registrations else None
        ceiling = contract['ceiling_minor'] if contract and contract['currency'] == current['currency'] else None
        used = sum(account.values())
        available = ceiling-used if ceiling is not None else None
        quantity_limits = {(p['merchant'], p['sku']): p['ceiling']
                           for p in contract['quantity_limits']} if contract else {}
        # Product quantity minima require the current contract's signed limits.
        qty_used_by_product = {}
        for value in reservations.values():
            if value['contract_id'] != family or OBLIGATION.get(value['state']) is None:
                continue
            for p in value['products']:
                key = (p['merchant'], p['sku'])
                if p['unit'] == 'each':
                    qty_used_by_product[key] = qty_used_by_product.get(key, 0) + p['quantity']
        qty_available = (min(quantity_limits[k]-qty_used_by_product.get(k, 0)
                             for k in current_products) if current_products and
                             all(k in quantity_limits for k in current_products) else None)
        commits = [(r, p, t) for r, p, t in agent_events
                   if r['event_type'] == 'simulated_reconciliation' and p['state'] == 'COMMITTED']
        family_commits = [(r,p,t) for r,p,t in events if r['event_type'] == 'simulated_reconciliation'
                          and r['contract_id'] == family and p['state'] == 'COMMITTED']
        out = {
            'prior_unique_attempts_1h': history_value(sum(recent(e, '1h') for e in proposals)),
            'prior_unique_attempts_24h': history_value(sum(recent(e, '24h') for e in proposals)),
            'prior_unique_attempts_7d': history_value(len(recent7)),
            'prior_retries_24h': history_value(sum(recent(e, '24h') for e in retries)),
            'prior_denials_24h': history_value(len({r['operation_id'] for r,p,t in denials
                                                  if recent((r,p,t), '24h')})),
            'prior_commits_24h': history_value(len({r['operation_id'] for r,p,t in commits
                                                    if recent((r,p,t), '24h')})),
            'seconds_since_previous_attempt': history_value((cutoff-prior_time).total_seconds()
                                                         if prior_time else None),
            'prior_committed_minor_24h': history_value(sum(p['amount_minor'] for r,p,t in family_commits
                                                        if recent((r,p,t), '24h') and
                                                        p['currency'] == current['currency'])),
            'prior_allocated_minor_24h': history_value(sum(p['amount_minor'] for r,p,t in events
                if r['event_type'] == 'reservation_created' and recent((r,p,t), '24h')
                and r['contract_id'] == family and p['currency'] == current['currency'])),
            'budget_committed_minor': history_value(account['committed'] if ceiling is not None else None),
            'budget_reserved_minor': history_value(account['reserved'] if ceiling is not None else None),
            'budget_uncertain_minor': history_value(account['uncertain'] if ceiling is not None else None),
            'budget_available_minor': history_value(available),
            'budget_utilization_ratio': history_value(used/ceiling if ceiling else None),
            'proposed_amount_minor': current['amount_minor'],
            'proposed_to_available_ratio': history_value(current['amount_minor']/available
                                                         if available and available > 0 else None),
            'proposed_vs_prior_mean_ratio': history_value(current['amount_minor'] /
                (sum(prior_amounts)/len(prior_amounts)) if prior_amounts else None),
            'merchant_novel': history_value(int(current['merchant'] not in
                                                {p['merchant'] for _,p,_ in proposals})),
            'product_novel': history_value(int(any(k not in prior_products for k in current_products))),
            'distinct_merchants_7d': history_value(len({p['merchant'] for _,p,_ in recent7})),
            'distinct_products_7d': history_value(len({(x['merchant'],x['sku'])
                for _,p,_ in recent7 for x in p['products']})),
            'repeated_product_attempts_7d': history_value(sum(1 for _,p,_ in recent7
                if any((x['merchant'],x['sku']) in current_products for x in p['products']))),
            'current_product_quantity_committed': history_value(quantity['committed'] if qty_available is not None else None),
            'current_product_quantity_reserved': history_value(quantity['reserved'] if qty_available is not None else None),
            'current_product_quantity_uncertain': history_value(quantity['uncertain'] if qty_available is not None else None),
            'min_product_quantity_available': history_value(qty_available),
            'approval_requests_24h': history_value(sum(r['event_type']=='approval_requested' and recent((r,p,t),'24h')
                                                     for r,p,t in approvals)),
            'approval_rejections_24h': history_value(sum(r['event_type']=='approval_decided' and
                                                        p['decision']=='rejected' and recent((r,p,t),'24h')
                                                        for r,p,t in approvals)),
            'approval_revocations_24h': history_value(sum(r['event_type']=='approval_revoked' and
                                                         recent((r,p,t),'24h') for r,p,t in approvals)),
            'contract_revisions_7d': history_value(sum(r['revision'] > 1 and recent((r,p,t),'7d')
                                                   for r,p,t in registrations)),
            'usable_prior_operations': history_value(len(proposals)),
            'history_age_seconds': history_value((cutoff-proposals[0][2]).total_seconds()
                                                 if proposals else None),
            'cold_start': int(not proposals) if complete else None,
            'history_complete': int(complete),
        }
        return out
