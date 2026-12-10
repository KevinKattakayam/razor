"""Reproducible self-contained local evidence bundles. No provider submission."""
import json
import re
from pydantic import Field,StrictStr,StrictInt
from authorization.contracts import StrictModel
from .codec import digest,encode


class EvidencePackage(StrictModel):
    schema_version:StrictStr=Field(pattern=r'^razor-case-evidence-package-v1$')
    case_id:StrictStr
    cutoff_at:StrictStr
    cutoff_sequence:StrictInt=Field(ge=0)
    artifacts:dict
    manifest:dict[StrictStr,StrictStr]
    content_digest:StrictStr=Field(pattern=r'^[0-9a-f]{64}$')


def build(case_id,cutoff,sequence,artifacts):
    manifest={k:digest(v) for k,v in sorted(artifacts.items())}
    package={'schema_version':'razor-case-evidence-package-v1','case_id':case_id,'cutoff_at':cutoff,
        'cutoff_sequence':sequence,'artifacts':artifacts,'manifest':manifest}
    package['content_digest']=digest(package)
    encode(package)
    return package


def verify(package,expected_digest=None):
    try:
        package=EvidencePackage.model_validate_json(encode(package)).model_dump()
        if not package['artifacts'] or set(package['artifacts'])!=set(package['manifest']):return {'valid':False,'reason':'missing_or_extra_artifact'}
        for name,value in package['artifacts'].items():
            if re.fullmatch(r'[a-z][a-z0-9_]{0,40}\.json',name) is None:return {'valid':False,'reason':'unsafe_artifact_name'}
            if digest(value)!=package['manifest'][name]:return {'valid':False,'reason':'artifact_digest_mismatch','artifact':name}
        if expected_digest is not None and package['content_digest']!=expected_digest:
            return {'valid':False,'reason':'trusted_package_digest_mismatch'}
        claimed=package.pop('content_digest')
        if claimed!=digest(package):return {'valid':False,'reason':'package_digest_mismatch'}
        return {'valid':True,'reason':'local_content_integrity_verified','limitations':
            ['A rehashed replacement needs comparison with a trusted stored package digest.',
             'Integrity does not prove external authenticity or legal admissibility.']}
    except (ValueError,TypeError):return {'valid':False,'reason':'malformed_or_oversized_package'}


def required(kind,entries):
    kinds={r['kind'] for r in entries}
    profiles={'SUPPLIER_PAYOUT':{'operation','contract','snapshot','approval_projection','reservation','permit'},
        'AI_AGENT_SECURITY':{'legacy_diagnostic'},'MANDATE':{'contract','journal'},
        'CUSTOMER_PAYMENT_DISPUTE':{'legacy_diagnostic','provider_dispute_reference'}}
    missing=sorted(profiles[kind]-kinds)
    # A gateway advisory case may have actual authority and risk evidence without a legacy packet.
    if kind=='AI_AGENT_SECURITY' and {'operation','contract','advisory'}<=kinds:missing=[]
    return {'profile':kind,'missing_required_evidence':missing,
        'limitations':['Local preparation is not provider-specific formatting or successful submission.',
                      'Rejected requests may legitimately lack approval, reservation or permit; absence is visible.']}
