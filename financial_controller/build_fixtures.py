"""Predeclared author-provisional controller cases; no provider calls."""
import json
from pathlib import Path

OUT=Path(__file__).with_name('fixtures')/'development_v1.json'


def build():
    rows=[]
    types={8:'utility_bill',9:'utility_bill',10:'corporate_expense',
           11:'corporate_expense',12:'employee_reimbursement'}
    for n in range(1,19):
        rows.append({'case_id':f'ctrl-{n:02}','source_case_id':f'bank-{n:02}',
            'operation_type':types.get(n,'supplier_invoice'),
            'variant':'source_observation','author_expected_advisory':'HOLD_FOR_VERIFICATION',
            'annotation_status':'author_provisional',
            'rationale':'A required external obligation, bill or expense fact lacks verified local support.'})
    variants=[
        ('high_amount','supplier_invoice','HOLD_FOR_VERIFICATION','bank-01'),
        ('uncertain_exposure','supplier_invoice','HOLD_FOR_VERIFICATION','bank-01'),
        ('hard_deny_favorable_neural','corporate_expense','HARD_POLICY_DENIAL','bank-10'),
        ('semantic_unavailable','local_purchase','PROCEED_CANDIDATE','bank-01'),
        ('local_purchase_supported','local_purchase','PROCEED_CANDIDATE','bank-01'),
        ('local_purchase_ambiguous','local_purchase','REQUEST_CLARIFICATION','bank-01'),
        ('local_purchase_preference','local_purchase','REQUIRE_CONFIRMATION','bank-01'),
        ('cold_start','local_purchase','PROCEED_CANDIDATE','bank-01'),
        ('rapid_attempts','local_purchase','REQUIRE_CONFIRMATION','bank-01'),
    ]
    for n,(variant,op_type,expected,source) in enumerate(variants,19):
        rows.append({'case_id':f'ctrl-{n:02}','source_case_id':source,
            'operation_type':op_type,'variant':variant,
            'author_expected_advisory':expected,'annotation_status':'author_provisional',
            'rationale':'Isolated development contrast; expected recommendation was authored before execution.'})
    return {'dataset_version':'razor-controller-dev-v1','partition':'development_only',
            'approval_policy':'author_provisional_fixture_approved_except_where_stated',
            'risk_policy':'author_provisional_hard_checks_no_real_execution',
            'annotation_status':'author_provisional_zero_independent_reviews',
            'source_run':'financial_provenance/results/banking_development_v1_3',
            'cases':rows}


if __name__=='__main__':
    OUT.parent.mkdir(parents=True,exist_ok=True)
    with OUT.open('x') as f:
        json.dump(build(),f,indent=2,sort_keys=True);f.write('\n')
    print(OUT)
