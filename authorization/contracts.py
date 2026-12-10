"""Strict native v1 contract and Ed25519 envelope. Signatures cover canonical UTF-8 JSON."""
from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime, timezone, timedelta
from typing import Literal

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator, model_validator

MAX_DOCUMENT_BYTES = 16384
MAX_MINOR_UNITS = 10**12


def parse_json_strict(raw: bytes | str) -> dict:
    if isinstance(raw, str):
        raw = raw.encode('utf-8', errors='strict')
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise ValueError('authorization document too large')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('duplicate JSON key')
            result[key] = value
        return result
    value = json.loads(raw.decode('utf-8', errors='strict'), object_pairs_hook=pairs,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON value')))
    if not isinstance(value, dict):
        raise ValueError('authorization document must be an object')
    return value


def canonical(value: dict) -> bytes:
    data = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False).encode('utf-8')
    if len(data) > MAX_DOCUMENT_BYTES:
        raise ValueError('authorization document too large')
    return data


def utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError('timezone required')
    return value.astimezone(timezone.utc)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True)


class IntentContract(StrictModel):
    schema_version: Literal['razor-intent-v1']
    contract_id: StrictStr = Field(min_length=1, max_length=128)
    revision: StrictInt = Field(ge=1)
    issuer_id: StrictStr = Field(min_length=1, max_length=128)
    key_id: StrictStr = Field(min_length=1, max_length=128)
    tenant_id: StrictStr = Field(min_length=1, max_length=128)
    principal_id: StrictStr = Field(min_length=1, max_length=128)
    agent_id: StrictStr = Field(min_length=1, max_length=128)
    audience: StrictStr = Field(min_length=1, max_length=128)
    issued_at: datetime
    not_before: datetime
    expires_at: datetime
    currency: Literal['INR']
    max_amount_minor: StrictInt = Field(ge=1, le=MAX_MINOR_UNITS)
    max_cumulative_minor: StrictInt = Field(ge=1, le=MAX_MINOR_UNITS)
    allowed_actions: tuple[Literal['payment'], ...] = Field(min_length=1)
    prohibited_actions: tuple[Literal['payment'], ...] = ()
    allowed_merchants: tuple[StrictStr, ...] = Field(min_length=1)
    allowed_beneficiaries: tuple[StrictStr, ...] = Field(min_length=1)
    allowed_categories: tuple[StrictStr, ...] = Field(min_length=1)
    prohibited_categories: tuple[StrictStr, ...] = ()
    objective: StrictStr = Field(min_length=1, max_length=1000)
    exclusions: tuple[StrictStr, ...] = ()
    acceptable_substitutions: tuple[StrictStr, ...] = ()
    soft_preferences: tuple[StrictStr, ...] = ()
    confirmation_triggers: tuple[StrictStr, ...] = ()
    upstream_evidence_ref: StrictStr | None = None

    @field_validator('issued_at', 'not_before', 'expires_at')
    @classmethod
    def valid_time(cls, value):
        return utc(value)

    @field_validator('allowed_actions', 'prohibited_actions', 'allowed_merchants',
                     'allowed_beneficiaries', 'allowed_categories', 'prohibited_categories',
                     'exclusions', 'acceptable_substitutions', 'soft_preferences', 'confirmation_triggers')
    @classmethod
    def valid_list(cls, value):
        if len(value) > 100 or len(set(value)) != len(value) or any(not item or item == '*' for item in value):
            raise ValueError('list contains duplicate, empty, wildcard or too many entries')
        return value

    @model_validator(mode='after')
    def valid_scope(self):
        if self.issued_at > self.not_before or self.not_before >= self.expires_at or self.expires_at - self.issued_at > timedelta(days=366):
            raise ValueError('invalid authorization time window')
        if self.max_cumulative_minor < self.max_amount_minor:
            raise ValueError('cumulative ceiling below transaction ceiling')
        if set(self.allowed_actions) & set(self.prohibited_actions):
            raise ValueError('action allowed and prohibited')
        if set(self.allowed_categories) & set(self.prohibited_categories):
            raise ValueError('category allowed and prohibited')
        return self

    def signed_bytes(self) -> bytes:
        return canonical(self.model_dump(mode='json'))

    def digest(self) -> str:
        return hashlib.sha256(self.signed_bytes()).hexdigest()


class ProductIdentity(StrictModel):
    """Local catalog identity; equal SKU strings at different merchants are distinct."""
    merchant_id: StrictStr = Field(min_length=1, max_length=128)
    sku: StrictStr = Field(min_length=1, max_length=128)

    @model_validator(mode='after')
    def no_wildcards(self):
        if '*' in (self.merchant_id, self.sku):
            raise ValueError('wildcard product identity unsupported')
        return self


class ProductLimit(StrictModel):
    product: ProductIdentity
    max_per_operation: StrictInt = Field(ge=1, le=1000000)
    max_cumulative: StrictInt = Field(ge=1, le=1000000)
    max_unit_price_minor: StrictInt = Field(ge=1, le=MAX_MINOR_UNITS)
    unit: Literal['each'] = 'each'

    @model_validator(mode='after')
    def ceilings(self):
        if self.max_cumulative < self.max_per_operation:
            raise ValueError('cumulative quantity below operation quantity')
        return self


class ProductSubstitution(StrictModel):
    source: ProductIdentity
    substitute: ProductIdentity

    @model_validator(mode='after')
    def distinct(self):
        if self.source == self.substitute:
            raise ValueError('self substitution')
        return self


class IntentContractV2(IntentContract):
    schema_version: Literal['razor-intent-v2']
    allowed_products: tuple[ProductIdentity, ...] = Field(min_length=1, max_length=100)
    prohibited_products: tuple[ProductIdentity, ...] = ()
    product_limits: tuple[ProductLimit, ...] = Field(min_length=1, max_length=100)
    substitutions: tuple[ProductSubstitution, ...] = ()

    @model_validator(mode='after')
    def valid_product_scope(self):
        allowed = set(self.allowed_products)
        prohibited = set(self.prohibited_products)
        limits = [x.product for x in self.product_limits]
        if len(allowed) != len(self.allowed_products) or len(prohibited) != len(self.prohibited_products):
            raise ValueError('duplicate product identity')
        if allowed & prohibited or len(set(limits)) != len(limits):
            raise ValueError('conflicting product constraints')
        targets = [x.substitute for x in self.substitutions]
        if len(set(targets)) != len(targets):
            raise ValueError('ambiguous substitution target')
        if any(x.source not in allowed or x.substitute in prohibited for x in self.substitutions):
            raise ValueError('invalid substitution scope')
        if set(limits) != allowed | set(targets):
            raise ValueError('every permitted product requires an exact limit')
        if any(x.merchant_id not in self.allowed_merchants for x in allowed | set(targets) | prohibited):
            raise ValueError('product outside merchant scope')
        return self


from .banking import BankingContract


class SignedContract(StrictModel):
    envelope_version: Literal['razor-ed25519-v1', 'razor-ed25519-v2', 'razor-ed25519-v3']
    algorithm: Literal['Ed25519']
    contract: IntentContract | IntentContractV2 | BankingContract
    signature: StrictStr = Field(min_length=86, max_length=88)

    @model_validator(mode='after')
    def matching_version(self):
        expected = 'razor-ed25519-v3' if isinstance(self.contract, BankingContract) else 'razor-ed25519-v2' if isinstance(self.contract, IntentContractV2) else 'razor-ed25519-v1'
        if self.envelope_version != expected:
            raise ValueError('contract/envelope version mismatch')
        return self

    @classmethod
    def from_json(cls, raw: bytes | str) -> "SignedContract":
        return cls.model_validate_json(canonical(parse_json_strict(raw)))

    def signature_bytes(self) -> bytes:
        encoded = self.signature
        if '=' in encoded or not all(c.isalnum() or c in '-_' for c in encoded):
            raise ValueError('invalid signature encoding')
        data = base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4))
        if len(data) != 64 or base64.urlsafe_b64encode(data).decode().rstrip('=') != encoded:
            raise ValueError('invalid signature encoding')
        return data


def sign_contract(contract: IntentContract | IntentContractV2 | BankingContract, private_key: Ed25519PrivateKey) -> SignedContract:
    signature = private_key.sign(contract.signed_bytes())
    return SignedContract(envelope_version='razor-ed25519-v3' if isinstance(contract, BankingContract) else 'razor-ed25519-v2' if isinstance(contract, IntentContractV2) else 'razor-ed25519-v1', algorithm='Ed25519', contract=contract,
                          signature=base64.urlsafe_b64encode(signature).decode().rstrip('='))


class ProposedAction(StrictModel):
    contract_id: StrictStr
    revision: StrictInt
    tenant_id: StrictStr
    principal_id: StrictStr
    agent_id: StrictStr
    audience: StrictStr
    action: Literal['payment']
    currency: Literal['INR']
    amount_minor: StrictInt = Field(ge=1, le=MAX_MINOR_UNITS)
    merchant_id: StrictStr = Field(min_length=1)
    beneficiary_id: StrictStr = Field(min_length=1)
    categories: tuple[StrictStr, ...] = Field(min_length=1)

    @field_validator('categories')
    @classmethod
    def valid_categories(cls, value):
        if len(set(value)) != len(value) or any(not x or x == '*' for x in value):
            raise ValueError('invalid categories')
        return value


class ProposedItem(StrictModel):
    product: ProductIdentity
    category: StrictStr = Field(min_length=1, max_length=128)
    quantity: StrictInt = Field(ge=1, le=1000000)
    unit: Literal['each']
    unit_price_minor: StrictInt = Field(ge=1, le=MAX_MINOR_UNITS)


class ProposedActionV2(ProposedAction):
    items: tuple[ProposedItem, ...] = Field(min_length=1, max_length=100)
