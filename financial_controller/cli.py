"""Reproducible offline controller comparisons, never an execution route."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import resource
import subprocess
import time
from datetime import datetime
from pathlib import Path

from authorization.contracts import canonical
from financial_provenance import EvidenceCase, make_assertion
from financial_provenance.engine import analyze as provenance_analyze
from financial_provenance.cli import FIXTURE as PROVENANCE_FIXTURE

from .engine import decide
from .adapters import with_verified_facts
from .models import ControllerConfig, DecisionContext, Exposure, HardCheck, envelope

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=Path(__file__).with_name('fixtures')/'development_v1.json'
CONFIG=Path(__file__).with_name('config_v1.json')
SOURCE=ROOT/'financial_provenance/results/banking_development_v1_3'


def digest(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _changed_assertion(a, *, value):
    return make_assertion(**{**a.model_dump(exclude={'content_digest','schema_version'}),'value':value})


def _context(spec, source_case, prior_result, *, backend=None):
    case=EvidenceCase.model_validate_json(json.dumps(source_case['runtime']))
    variant=spec['variant']
    local_purchase=spec['operation_type']=='local_purchase'
    if variant=='high_amount':
        case=case.model_copy(update={'assertions':tuple(_changed_assertion(a,value=800000)
            if a.fact_type=='amount_minor' else a for a in case.assertions)})
    amount=next(a.value for a in case.assertions if a.fact_type=='amount_minor' and a.source_type=='local_operation')
    beneficiary=next(a.value for a in case.assertions if a.fact_type=='beneficiary_id' and a.source_type=='local_merchant_registry')
    purpose=next(a.value for a in case.assertions if a.fact_type=='payment_purpose' and a.source_type=='signed_contract')
    op_digest=hashlib.sha256(canonical({'tenant':case.tenant_id,'principal':case.principal_id,
        'beneficiary':beneficiary,'amount_minor':amount,'currency':'INR','purpose':purpose,
        'operation_type':spec['operation_type'],'fixture_nonce':'controller-development-v1'})).hexdigest()
    contract_digest=None
    if local_purchase:
        contract_digest=hashlib.sha256(canonical({'fixture_purpose':purpose,
            'tenant':case.tenant_id,'principal':case.principal_id})).hexdigest()
        extras=[]
        for fact,value in (('contract_digest',contract_digest),('operation_digest',op_digest),
                           ('merchant_id','local-shop')):
            extras.append(make_assertion(evidence_id='fixture-'+fact,tenant_id=case.tenant_id,
                principal_id=case.principal_id,fact_type=fact,value=value,source_id='operation',
                source_type='local_operation',verification='locally_verified',source_revision=1,
                observed_at=case.cutoff_at,available_at=case.cutoff_at))
        grants=tuple(g.model_copy(update={'eligible_facts':g.eligible_facts+('contract_digest',
            'operation_digest','merchant_id')}) if g.source_id=='operation' else g for g in case.source_grants)
        case=case.model_copy(update={'assertions':case.assertions+tuple(extras),'source_grants':grants})
    provenance=provenance_analyze(case) if variant=='high_amount' or local_purchase else prior_result
    provenance=with_verified_facts(provenance,case.assertions)
    meta={'tenant_id':case.tenant_id,'principal_id':case.principal_id,'agent_id':'offline-agent',
          'operation_digest':op_digest,'contract_digest':contract_digest,
          'contract_revision':1 if local_purchase else None,'cutoff_at':case.cutoff_at}
    prov_env=envelope('provenance',meta,provenance,provenance['analysis_version'])
    semantic_payload=None
    if source_case.get('semantic_refs') and prior_result['semantic'].get('status')=='advisory_general_nli':
        semantic_payload={'evidence_version':'razor-financial-purpose-semantic-v1',
            'analysis_cutoff':case.cutoff_at.isoformat(),'domain_outcome':'UNRESOLVED',
            'method':'reused_pinned_local_nli_advisory',
            'neural_evidence':prior_result['semantic'],
            'financial_execution_authorized':False,'decision_effect':'none_shadow_only'}
    if variant=='hard_deny_favorable_neural':
        if backend is None:
            semantic_payload={'evidence_version':'razor-financial-purpose-semantic-v1',
                'analysis_cutoff':case.cutoff_at.isoformat(),'domain_outcome':'UNRESOLVED',
                'method':'local_model_unavailable','financial_execution_authorized':False,
                'decision_effect':'none_shadow_only'}
        else:
            raw=backend.infer('This payment is for approved travel expense.',
                              'This payment is for approved travel expense.')
            semantic_payload={'evidence_version':'razor-financial-purpose-semantic-v1',
                'analysis_cutoff':case.cutoff_at.isoformat(),'domain_outcome':'UNRESOLVED',
                'method':'pinned_local_nli_advisory','neural_evidence':raw,
                'financial_execution_authorized':False,'decision_effect':'none_shadow_only'}
    fixture_outcome={'local_purchase_supported':'SUPPORTED',
        'local_purchase_ambiguous':'UNRESOLVED','local_purchase_preference':'PREFERENCE_DEVIATION'}
    if variant in fixture_outcome:
        semantic_payload={'evidence_version':'razor-financial-purpose-semantic-v1',
            'analysis_cutoff':case.cutoff_at.isoformat(),'domain_outcome':fixture_outcome[variant],
            'method':'author_provisional_fixture_no_neural_inference',
            'financial_execution_authorized':False,'decision_effect':'none_shadow_only'}
    if variant=='semantic_unavailable': semantic_payload=None
    semantic_env=envelope('semantic',meta,semantic_payload,
        semantic_payload['evidence_version']) if semantic_payload else None
    behaviour_payload=None
    if variant in ('cold_start','rapid_attempts'):
        behaviour_payload={'analysis_version':'razor-behaviour-analysis-v1',
            'analysis_timestamp':case.cutoff_at.isoformat(),
            'history_available':variant!='cold_start',
            'observations':[] if variant=='cold_start' else
                [{'observation_type':'rapid_proposals','method':'author_provisional_fixture',
                  'reference_sample_count':3}],
            'source_trust':'author_provisional_fixture_not_trusted_34_feature_extraction',
            'execution_authorized':False,'decision_effect':'none_shadow_only'}
    behaviour_env=envelope('behaviour',meta,behaviour_payload,
        behaviour_payload['analysis_version']) if behaviour_payload else None
    uncertain=300000 if variant=='uncertain_exposure' else 0
    exposure=Exposure(currency='INR',proposed_minor=amount,ceiling_minor=2000000,
        committed_minor=0,reserved_minor=0,uncertain_minor=uncertain,
        available_minor=2000000-uncertain,source='author_provisional_fixture')
    checks=tuple(HardCheck(name=name,status='DENY' if variant=='hard_deny_favorable_neural'
        and name=='authorization' else 'PASS',reason_code='AUTHOR_PROVISIONAL_DENIAL' if
        variant=='hard_deny_favorable_neural' and name=='authorization' else
        'AUTHOR_PROVISIONAL_PASS_NOT_REAL_AUTHORITY',source='author_provisional_fixture')
        for name in ('authorization','structured_intent','financial_policy','execution_restrictions'))
    return DecisionContext(context_version='razor-financial-decision-context-v1',
        **meta,contract_version='author_provisional_fixture' if local_purchase else None,
        operation_type=spec['operation_type'],payment_purpose=purpose,
        beneficiary_id=beneficiary,merchant_id='local-shop' if local_purchase else None,
        hard_checks=checks,exposure=exposure,
        approval_state='pending' if spec['source_case_id']=='bank-12' else 'approved',
        provenance=prov_env,semantic=semantic_env,behaviour=behaviour_env,
        boundary='author_provisional_fixture')


def run(output: Path, *, neural: bool=True):
    fixture=json.loads(FIXTURE.read_text())
    if fixture['partition']!='development_only' or fixture['dataset_version']!='razor-controller-dev-v1':
        raise ValueError('unsupported_fixture_partition')
    prior_manifest=json.loads((SOURCE/'manifest.json').read_text())
    if prior_manifest['results_sha256']!=digest(SOURCE/'results.json') or prior_manifest['fixture_sha256']!=digest(PROVENANCE_FIXTURE):
        raise ValueError('source_run_hash_mismatch')
    source_rows={r['case_id']:r for r in json.loads((SOURCE/'results.json').read_text())}
    source_cases={r['case_id']:r for r in json.loads(PROVENANCE_FIXTURE.read_text())['cases']}
    backend=None; backend_status='disabled'
    if neural:
        from semantic_shadow.onnx_backend import LocalOnnxNLI,ModelUnavailable
        try:
            backend=LocalOnnxNLI(ROOT/'semantic_shadow/model_cache/xsmall-avx2',
                ROOT/'semantic_shadow/model_provision_manifest_v1.json')
            backend_status='pinned_local_cpu_available'
        except (ModelUnavailable,ImportError,OSError):
            backend_status='unavailable'
    config=ControllerConfig.model_validate_json(CONFIG.read_text())
    rows=[]; latencies=[]; end_to_end=[]
    for spec in fixture['cases']:
        assembly_started=time.perf_counter_ns()
        context=_context(spec,source_cases[spec['source_case_id']],
                         source_rows[spec['source_case_id']]['evidence'],backend=backend)
        started=time.perf_counter_ns()
        integrated=decide(context,config)
        latency=(time.perf_counter_ns()-started)/1e6
        total_latency=(time.perf_counter_ns()-assembly_started)/1e6
        latencies.append(latency)
        end_to_end.append(total_latency)
        baselines={'deterministic_only': 'DENY' if any(x.status=='DENY' for x in context.hard_checks)
                   else 'UNRESOLVED' if any(x.status=='UNRESOLVED' for x in context.hard_checks)
                   else 'HYPOTHETICAL_PASS_NOT_EXECUTION',
            'behaviour_only': [x.get('observation_type') for x in
                               (context.behaviour.payload.get('observations',[]) if context.behaviour else [])],
            'semantic_only': integrated['semantic_outcome'],
            'provenance_only': integrated['provenance_outcome']}
        rows.append({'case_id':spec['case_id'],'source_case_id':spec['source_case_id'],
            'operation_type':spec['operation_type'],'variant':spec['variant'],
            'author_expected_advisory':spec['author_expected_advisory'],
            'annotation_status':spec['annotation_status'],'baselines':baselines,
            'integrated':integrated,'controller_latency_ms':latency,
            'shadow_analysis_latency_ms':total_latency,
            'observed_matches_author_provisional':integrated['advisory_disposition']==spec['author_expected_advisory']})
    output.mkdir(parents=True,exist_ok=False)
    with (output/'decisions.json').open('x') as f:
        json.dump(rows,f,indent=2,sort_keys=True);f.write('\n')
    commit=subprocess.run(['git','rev-parse','HEAD'],capture_output=True,text=True,check=False)
    status=subprocess.run(['git','status','--porcelain'],capture_output=True,text=True,check=False)
    dispositions={x:sum(r['integrated']['advisory_disposition']==x for r in rows)
                  for x in sorted({r['integrated']['advisory_disposition'] for r in rows})}
    manifest={'run_version':'razor-controller-development-run-v1.4','fixture_sha256':digest(FIXTURE),
        'source_provenance_results_sha256':digest(SOURCE/'results.json'),
        'source_provenance_fixture_sha256':digest(PROVENANCE_FIXTURE),
        'decisions_sha256':digest(output/'decisions.json'),'config_sha256':digest(CONFIG),
        'case_count':len(rows),'dispositions':dispositions,
        'author_provisional_matches':sum(r['observed_matches_author_provisional'] for r in rows),
        'controller_latency_median_ms':sorted(latencies)[len(latencies)//2],
        'controller_latency_max_ms':max(latencies),'model_status':backend_status,
        'shadow_analysis_latency_median_ms':sorted(end_to_end)[len(end_to_end)//2],
        'shadow_analysis_latency_max_ms':max(end_to_end),
        'new_local_neural_requests':backend.request_count if backend else 0,
        'local_model_cache_hits':backend._score.cache_info().hits if backend else 0,
        'reused_prior_neural_evidence_cases':sum(r['source_case_id']=='bank-11' for r in rows),
        'model_revision':backend.revision if backend else None,
        'model_load_ms':backend.load_ms if backend else None,
        'max_process_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'external_ai_requests':0,'external_provider_invocations':0,
        'actual_external_execution_authorized':False,
        'annotation_status':fixture['annotation_status'],
        'git_commit':commit.stdout.strip(),'git_dirty':bool(status.stdout.strip()),
        'python':platform.python_version()}
    with (output/'manifest.json').open('x') as f:
        json.dump(manifest,f,indent=2,sort_keys=True);f.write('\n')
    (output/'SUMMARY.md').write_text('# Controller development run\n\n'
        f'{len(rows)} author-provisional offline cases; {dispositions}. '
        f'Matches to author expectations: {manifest["author_provisional_matches"]}. '
        'No operational payment decisions or provider effects occurred.\n')
    return manifest


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--output',required=True,type=Path)
    p.add_argument('--backend',choices=('local_onnx','disabled'),default='local_onnx')
    args=p.parse_args()
    print(json.dumps(run(args.output,neural=args.backend=='local_onnx'),indent=2,sort_keys=True))


if __name__=='__main__': main()
