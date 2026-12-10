"""Narrow export integration. Never changes liability routing or dispatches actions."""
from copy import deepcopy

from financial_controller.engine import decide


def attach_financial_advisory(packet, *, context, config, operation_digest,
                              contract_digest, contract_revision):
    """Return an export copy with freshly validated, scope-bound advisory evidence.

    Expected references must come from the investigator's trusted operation lookup.
    A packet without such a lookup cannot safely be joined by transaction ID alone.
    Raw source documents, beneficiary identifiers and behavioural payloads are omitted.
    """
    if (context.operation_digest, context.contract_digest, context.contract_revision) != (
            operation_digest, contract_digest, contract_revision):
        raise ValueError('layer4_advisory_reference_mismatch')
    record = decide(context, config)
    fields = ('decision_version', 'decision_id', 'controller_config_version',
              'operation_digest', 'contract_digest', 'contract_revision', 'cutoff_at',
              'advisory_disposition', 'existing_deterministic_outcome', 'hard_checks',
              'approval_state', 'exposure', 'provenance_outcome', 'provenance_issue_codes',
              'semantic_outcome', 'material_conflicts', 'missing_required_evidence',
              'evidence_refs', 'source_revisions', 'correlated_origin_groups',
              'reason_codes', 'explanations', 'recommended_next_action', 'limitations',
              'shadow_only', 'new_execution_authority',
              'actual_external_execution_authorized')
    output = deepcopy(packet.to_dict())
    output['financial_advisory'] = {key: deepcopy(record[key]) for key in fields}
    output['financial_advisory']['behaviour_observation_types'] = sorted({
        item['observation_type'] for item in record['behaviour_observations']
        if isinstance(item, dict) and isinstance(item.get('observation_type'), str)})
    return output
