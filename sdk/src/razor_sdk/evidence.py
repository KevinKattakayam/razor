"""Independent, dependency-free verifier for versioned Razor evidence bundles."""
import hashlib,re
from .transport import canonical


def verify_package(package,*,expected_digest=None):
    try:
        if set(package)!={'schema_version','case_id','cutoff_at','cutoff_sequence','artifacts','manifest','content_digest'}:
            return {'valid':False,'reason':'invalid_package_fields'}
        if package['schema_version']!='razor-case-evidence-package-v1' or type(package['cutoff_sequence']) is not int or package['cutoff_sequence']<0:
            return {'valid':False,'reason':'invalid_package_version_or_cutoff'}
        if len(canonical(package))>2_000_000:return {'valid':False,'reason':'package_too_large'}
        def digest(data):return hashlib.sha256(canonical(data)).hexdigest()
        if not package['artifacts'] or set(package['artifacts'])!=set(package['manifest']):return {'valid':False,'reason':'missing_or_extra_artifact'}
        for name,value in package['artifacts'].items():
            if not re.fullmatch(r'[a-z][a-z0-9_]{0,40}\.json',name):return {'valid':False,'reason':'unsafe_artifact_name'}
            if digest(value)!=package['manifest'][name]:return {'valid':False,'reason':'artifact_digest_mismatch'}
        if expected_digest is not None and expected_digest!=package['content_digest']:return {'valid':False,'reason':'trusted_digest_mismatch'}
        body={k:v for k,v in package.items() if k!='content_digest'}
        if digest(body)!=package['content_digest']:return {'valid':False,'reason':'package_digest_mismatch'}
        return {'valid':True,'reason':'local_content_integrity_verified','external_authenticity_established':False}
    except (ValueError,TypeError,KeyError,RecursionError):return {'valid':False,'reason':'malformed_package'}
