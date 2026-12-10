"""Authenticated local incident export; no dispute or mandate actions."""
from copy import deepcopy
import json


def attach_financial_binding(packet, *, firewall, auth, operation_id, operation_digest):
    evidence=firewall.evidence.export(auth=auth,operation_id=operation_id)
    if not evidence['snapshot']:
        raise ValueError('financial_snapshot_missing')
    snapshot=json.loads(evidence['snapshot']['document'])
    if snapshot['operation_digest']!=operation_digest:
        raise ValueError('financial_operation_mismatch')
    output=deepcopy(packet.to_dict())
    output['financial_evidence_binding']=evidence
    output['financial_evidence_binding']['authority_class']='locally_provisioned_simulation_only'
    return output
