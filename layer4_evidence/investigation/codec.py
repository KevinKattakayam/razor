"""Bounded canonical JSON and deterministic export redaction; never executes text."""
import hashlib
import json
import re

MAX_BYTES=2_000_000


def encode(value):
    raw=json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
    if len(raw)>MAX_BYTES:raise ValueError('investigation_document_too_large')
    return raw


def digest(value):return hashlib.sha256(encode(value)).hexdigest()


def redact(value,key=''):
    if re.search(r'(?i)(secret|password|api[_-]?key|token|credential|authorization_header|account_number|bank_account|vpa|email|phone|raw_body|webhook_signature)',key):
        return '[REDACTED]'
    if isinstance(value,dict):return {str(k):redact(v,str(k)) for k,v in value.items()}
    if isinstance(value,(tuple,list)):return [redact(v,key) for v in value]
    if isinstance(value,bytes):
        try:return redact(json.loads(value),key)
        except (ValueError,UnicodeError):return {'binary_sha256':hashlib.sha256(value).hexdigest()}
    if isinstance(value,str):
        # Embedded JSON source documents must receive the same field redaction.
        if key.endswith(('_json','document','body')):
            try:return redact(json.loads(value),key='parsed_document')
            except ValueError:pass
        if key.endswith(('_digest','_hash')):return value
        if key in ('digest','signature','content_digest','operation_digest','contract_digest','payload_digest','request_digest','evidence_digest'):
            return value
        value=re.sub(r'(?i)\b(?:bearer\s+|(?:api[_-]?key|password|secret|token)\s*[:=]\s*)[^\s,;]+','[REDACTED_SECRET]',value)
        value=re.sub(r'\b[A-Za-z0-9._-]+@[A-Za-z0-9._-]+\b','[REDACTED_ADDRESS]',value)
        return re.sub(r'\b[0-9]{9,}\b','[REDACTED_LONG_NUMBER]',value)
    return value
