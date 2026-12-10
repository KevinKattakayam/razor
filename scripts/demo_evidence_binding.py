"""Offline security demonstration reusing signed development fixtures and actual simulator."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests import test_evidence_binding as cases
from tests.test_execution_firewall import setup, AGENT


def run(output):
    output.mkdir(parents=True,exist_ok=False)
    scenarios={
        'valid_replay_restart':cases.test_real_effect_and_restart,
        'stale_evidence':cases.test_expiry_at_dispatch,
        'legacy_downgrade':cases.test_no_optional_legacy_downgrade,
        'update_before_authorization':cases.test_update_before_dispatch_authorization_wins,
        'update_after_authorization':cases.test_update_after_dispatch_authorization_does_not_undo_effect,
        'competing_dispatch':cases.test_competing_dispatch_single_consumption,
        'uncertain_then_reconciled':cases.test_uncertain_outcome_retains_evidence_and_exposure,
    }
    rows=[]
    for name,scenario in scenarios.items():
        directory=output/name
        directory.mkdir()
        fw=cases.bound.__wrapped__(setup.__wrapped__(directory))
        scenario(fw)
        with fw._db() as db:
            effects=db.execute("SELECT count(*) FROM simulated_provider_ops WHERE outcome='success'").fetchone()[0]
        evidence=fw.evidence.export(auth=AGENT,operation_id='op') if name!='legacy_downgrade' else None
        rows.append({'scenario':name,'provider_invocations':fw.provider.invocation_count(tenant='t'),
            'unique_successful_simulated_effects':effects,'evidence':evidence,
            'consistency_errors':fw.ledger.check_consistency()})
    for name,kind,change in [('beneficiary_change','beneficiary',{'destination_ref':'synthetic:changed'}),
                             ('obligation_amount_change','purchase_obligation',{'amount_minor':599999})]:
        directory=output/name; directory.mkdir()
        fw=cases.bound.__wrapped__(setup.__wrapped__(directory))
        cases.test_changed_evidence_prevents_dispatch(fw,kind,change)
        rows.append({'scenario':name,'provider_invocations':fw.provider.invocation_count(tenant='t'),
            'unique_successful_simulated_effects':0,
            'evidence':fw.evidence.export(auth=AGENT,operation_id='op'),
            'consistency_errors':fw.ledger.check_consistency()})
    result={'version':'razor-evidence-binding-demo-v1','workflow':'local_catalog_purchase_not_bank_transfer',
        'external_provider_writes':0,'neural_requests':0,'scenarios':rows,
        'total_provider_invocations':sum(r['provider_invocations'] for r in rows),
        'total_unique_successful_simulated_effects':sum(r['unique_successful_simulated_effects'] for r in rows)}
    (output/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='scenarios'},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',required=True,type=Path)
    run(parser.parse_args().output)
