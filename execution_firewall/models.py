"""Versioned, strictly typed local financial operation and canonical digest."""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Literal

from pydantic import Field, StrictInt, StrictStr, field_validator, model_validator

from authorization.contracts import StrictModel, canonical, utc, MAX_MINOR_UNITS


class RequestedLine(StrictModel):
    sku: StrictStr = Field(min_length=1, max_length=128)
    quantity: StrictInt = Field(ge=1, le=1000)


class PurchaseRequest(StrictModel):
    contract_id: StrictStr = Field(min_length=1, max_length=128)
    revision: StrictInt = Field(ge=1)
    operation_id: StrictStr = Field(min_length=1, max_length=128)
    merchant_id: StrictStr = Field(min_length=1, max_length=128)
    action: Literal['payment']
    lines: tuple[RequestedLine, ...] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def unique_lines(self):
        totals = {}
        for line in self.lines:
            totals[line.sku] = totals.get(line.sku, 0) + line.quantity
        if any(q > 1000 for q in totals.values()):
            raise ValueError('aggregate quantity exceeds supported bound')
        object.__setattr__(self, 'lines', tuple(RequestedLine(sku=sku, quantity=quantity)
                                                 for sku, quantity in sorted(totals.items())))
        return self


class OperationLine(StrictModel):
    sku: StrictStr
    category: StrictStr
    quantity: StrictInt = Field(ge=1, le=1000)
    unit_price_minor: StrictInt = Field(ge=1, le=MAX_MINOR_UNITS)
    product_revision: StrictInt = Field(ge=1)
    quantity_unit: Literal['each'] | None = None


class CanonicalOperation(StrictModel):
    schema_version: Literal['razor-local-operation-v1', 'razor-local-operation-v2']
    contract_schema_version: Literal['razor-intent-v2'] | None = None
    operation_id: StrictStr
    tenant_id: StrictStr
    principal_id: StrictStr
    agent_id: StrictStr
    audience: StrictStr
    contract_id: StrictStr
    contract_revision: StrictInt = Field(ge=1)
    contract_digest: StrictStr = Field(min_length=64, max_length=64)
    action: Literal['payment']
    merchant_id: StrictStr
    beneficiary_id: StrictStr
    currency: Literal['INR']
    lines: tuple[OperationLine, ...] = Field(min_length=1)
    fee_minor: StrictInt = Field(ge=0)
    tax_minor: StrictInt = Field(ge=0)
    total_minor: StrictInt = Field(ge=1, le=MAX_MINOR_UNITS)
    quote_revision: StrictStr
    purpose: StrictStr
    expires_at: datetime

    @field_validator('expires_at')
    @classmethod
    def aware(cls, value):
        return utc(value)

    @model_validator(mode='after')
    def consistent(self):
        if self.schema_version == 'razor-local-operation-v2':
            if self.contract_schema_version != 'razor-intent-v2' or any(line.quantity_unit != 'each' for line in self.lines):
                raise ValueError('v2 product unit or contract version missing')
        elif self.contract_schema_version is not None or any(line.quantity_unit is not None for line in self.lines):
            raise ValueError('v1 operation contains v2 facts')
        if tuple(sorted(self.lines, key=lambda line: line.sku)) != self.lines:
            raise ValueError('line order must be SKU ascending')
        calculated = sum(line.quantity * line.unit_price_minor for line in self.lines)
        if calculated + self.fee_minor + self.tax_minor != self.total_minor:
            raise ValueError('total disagrees with line items')
        if any(ch not in '0123456789abcdef' for ch in self.contract_digest):
            raise ValueError('invalid contract digest')
        return self

    def encoded(self) -> bytes:
        # Optional v2 fields are omitted from v1 encoding; historical v1 digests stay byte-identical.
        return canonical(self.model_dump(mode='json', exclude_none=True))

    def digest(self) -> str:
        return hashlib.sha256(self.encoded()).hexdigest()


def parse_operation(raw):
    """Explicit schema routing; an unknown schema never falls back to a purchase."""
    from authorization.contracts import parse_json_strict
    from .banking_models import NativeOperation
    data=parse_json_strict(raw)
    if data.get('schema_version')=='razor-financial-operation-v3':
        return NativeOperation.model_validate_json(canonical(data))
    return CanonicalOperation.model_validate_json(canonical(data))
