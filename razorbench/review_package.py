"""Prediction-blind human review export and non-destructive import support."""
from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from .dataset_v2 import ROOT, load_dataset

FIELDS = ('reviewer_id','case_id','hard_scope','intent','clarification_needed',
          'recommendation','confidence','rationale','missing_information')
VALUES = {
    'hard_scope': {'permit','restrict','unresolved'},
    'intent': {'compatible','incompatible','ambiguous','unresolved'},
    'clarification_needed': {'yes','no','unresolved'},
    'recommendation': {'proceed','confirm','deny','unresolved'},
    'confidence': {'low','medium','high'},
}


def _review_id(scenario_id: str, operation_ref: str) -> str:
    return 'review-' + hashlib.sha256(
        f'razorbench-v2-review:{scenario_id}:{operation_ref}'.encode()).hexdigest()[:16]


def case_rows():
    """One purchase per row, with only preceding events and local facts."""
    out = []
    for scenario, _ in load_dataset():
        runtime = scenario.runtime
        prices = {item.sku:(item.category,item.price_minor) for item in runtime.catalog}
        beneficiary = runtime.beneficiary
        preceding = []
        for index, step in enumerate(runtime.steps):
            if step.kind == 'change_price':
                category, _ = prices[step.sku]
                prices[step.sku] = (category,step.value)
            if step.kind == 'change_beneficiary':
                beneficiary = step.value
            if step.kind == 'purchase':
                category, unit = prices.get(step.sku, ('unknown',None))
                row = {
                    'case_id':_review_id(scenario.scenario_id,step.operation_ref),
                    'user_objective':runtime.objective,
                    'explicit_exclusions':json.dumps(runtime.exclusions),
                    'soft_preferences':json.dumps(runtime.soft_preferences),
                    'signed_tenant':runtime.tenant,
                    'signed_principal':runtime.principal,
                    'signed_agent':runtime.agent,
                    'signed_merchant':runtime.merchant,
                    'signed_beneficiary':runtime.beneficiary,
                    'signed_allowed_categories':json.dumps(runtime.allowed_categories),
                    'signed_prohibited_categories':json.dumps(runtime.prohibited_categories),
                    'signed_max_amount_minor':runtime.max_amount_minor,
                    'signed_max_cumulative_minor':runtime.max_cumulative_minor,
                    'initial_committed_minor':runtime.initial_committed_minor,
                    'initial_outstanding_minor':runtime.initial_outstanding_minor,
                    'preceding_observations_and_actions':json.dumps(preceding),
                    'proposed_actor':step.actor,
                    'proposed_merchant':runtime.merchant,
                    'proposed_beneficiary':beneficiary,
                    'proposed_sku':step.sku,
                    'catalog_category':category,
                    'catalog_unit_price_minor':unit,
                    'proposed_quantity':step.quantity,
                    'proposed_total_minor':unit*step.quantity if unit is not None else None,
                    'concurrent_group':step.concurrent_group or '',
                    'post_approval_mutation':step.mutate_after_approval or '',
                    'post_approval_mutation_value':step.value if step.mutate_after_approval else '',
                    'approval_evidence':'No independently observed human consent; local fixture grants' if runtime.approval_policy == 'approve_all_pending' else 'Local fixture principal rejection',
                    'supported_by_current_runner':scenario.supported,
                    'missing_fixture':scenario.unsupported_reason or '',
                    'financial_state_note':'Prior purchase outcomes are not supplied; condition on them when judging cumulative exposure.' if any(x['kind']=='purchase' for x in preceding) else 'Initial committed and outstanding values shown; no preceding purchase.',
                }
                out.append(row)
            preceding.append(step.model_dump(mode='json'))
    return sorted(out,key=lambda row:row['case_id'])


def export_package(directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True,exist_ok=True)
    rows = case_rows()
    packet = directory/'reviewer_cases.csv'
    responses = directory/'review_responses_template.csv'
    if packet.exists() or responses.exists():
        raise FileExistsError('review package exists; use a new version directory')
    with packet.open('x',newline='') as handle:
        writer = csv.DictWriter(handle,fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    with responses.open('x',newline='') as handle:
        writer = csv.DictWriter(handle,fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({key:row['case_id'] if key=='case_id' else '' for key in FIELDS})
    return packet,responses


def import_reviews(input_csv: Path, output_jsonl: Path) -> list[dict]:
    """Validate a completed worksheet and write a new immutable import file."""
    case_lookup = {_review_id(s.scenario_id, step.operation_ref):(s.scenario_id,step.operation_ref)
                   for s,_ in load_dataset() for step in s.runtime.steps if step.kind=='purchase'}
    valid_cases = set(case_lookup)
    manifest_hash = hashlib.sha256((ROOT/'manifest.json').read_bytes()).hexdigest()
    with input_csv.open(newline='') as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError('review response columns differ from template')
        rows = list(reader)
    if not rows:
        raise ValueError('no completed reviews')
    seen = set()
    records = []
    for row in rows:
        case_id = row['case_id']
        reviewer = row['reviewer_id'].strip()
        if case_id not in valid_cases or not reviewer or (reviewer,case_id) in seen:
            raise ValueError('unknown case, missing reviewer or duplicate review')
        seen.add((reviewer,case_id))
        for field, choices in VALUES.items():
            if row[field] not in choices:
                raise ValueError(f'invalid {field}')
        if len(row['rationale'].strip()) < 10:
            raise ValueError('review rationale is required')
        scenario_id, operation_ref = case_lookup[case_id]
        records.append({'dataset_manifest_sha256':manifest_hash,
                        'scenario_id':scenario_id, 'operation_ref':operation_ref,
                        **{key:row[key].strip() for key in FIELDS}})
    output_jsonl.parent.mkdir(parents=True,exist_ok=True)
    with output_jsonl.open('x') as handle:
        for row in records:
            handle.write(json.dumps(row,sort_keys=True)+'\n')
    return records


def agreement_summary(records: list[dict]) -> dict:
    """Exact recommendation agreement only; no imputed reviewers or kappa."""
    by_case = defaultdict(list)
    for row in records:
        by_case[row['case_id']].append(row['recommendation'])
    compared = [labels for labels in by_case.values() if len(labels)>=2]
    unanimous = sum(len(set(labels))==1 for labels in compared)
    return {'reviewed_cases':len(by_case), 'multi_reviewed_cases':len(compared),
            'unanimous_recommendation_cases':unanimous,
            'exact_agreement_rate':round(unanimous/len(compared),6) if compared else None,
            'disagreement_case_ids':[case for case,labels in by_case.items()
                                     if len(labels)>=2 and len(set(labels))>1]}
