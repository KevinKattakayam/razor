"""Versioned local simulation attributes for read-only semantic analysis."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import Field, StrictStr, model_validator

from authorization.contracts import canonical
from .core import Strict


class LocalProductFacts(Strict):
    product_type: StrictStr = Field(min_length=1, max_length=64)
    brand: StrictStr | None = Field(default=None, max_length=64)
    sugar_content: Literal['contains sugar','contains no sugar'] | None = None
    dairy_content: Literal['contains dairy','contains no dairy'] | None = None
    nut_content: Literal['contains nuts','contains no nuts'] | None = None
    compatible_models: tuple[StrictStr, ...] = ()
    functional_claims: tuple[StrictStr, ...] = ()
    source: Literal['local_simulation_catalog','author_provisional_fixture'] = 'local_simulation_catalog'

    @model_validator(mode='after')
    def valid_models(self):
        if len(self.compatible_models) > 20 or len(set(self.compatible_models)) != len(self.compatible_models):
            raise ValueError('invalid compatibility list')
        if any(not x or len(x) > 80 for x in self.compatible_models):
            raise ValueError('invalid compatibility identifier')
        if len(self.functional_claims) > 10 or any(not x.strip() or len(x) > 200
                                                  for x in self.functional_claims):
            raise ValueError('invalid functional claim')
        return self


class LocalSemanticCatalog:
    """Trusted internal provisioning only; no transaction or MCP writer endpoint."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def provision(self, *, tenant: str, merchant: str, sku: str,
                  facts: LocalProductFacts, at: datetime | None = None) -> dict:
        if (not isinstance(facts, LocalProductFacts) or facts.source != 'local_simulation_catalog'
                or any(not x for x in (tenant,merchant,sku))):
            raise ValueError('invalid_catalog_facts')
        moment = at or datetime.now(timezone.utc)
        if moment.tzinfo is None or moment.utcoffset() is None:
            raise ValueError('catalog_time_not_aware')
        encoded = canonical(facts.model_dump(mode='json')).decode()
        digest = hashlib.sha256(encoded.encode()).hexdigest()
        with sqlite3.connect(self.path,timeout=20) as db:
            db.row_factory = sqlite3.Row
            db.execute('BEGIN IMMEDIATE')
            db.execute('''CREATE TABLE IF NOT EXISTS local_semantic_facts (
              tenant TEXT NOT NULL, merchant TEXT NOT NULL, sku TEXT NOT NULL,
              revision INTEGER NOT NULL, recorded_at TEXT NOT NULL,
              facts_json TEXT NOT NULL, digest TEXT NOT NULL,
              PRIMARY KEY (tenant,merchant,sku,revision))''')
            product = db.execute('SELECT active FROM local_products WHERE tenant=? AND merchant=? AND sku=?',
                                 (tenant,merchant,sku)).fetchone()
            if product is None or not product['active']:
                raise ValueError('local_product_unavailable')
            latest = db.execute('''SELECT revision,digest FROM local_semantic_facts
                WHERE tenant=? AND merchant=? AND sku=? ORDER BY revision DESC LIMIT 1''',
                (tenant,merchant,sku)).fetchone()
            if latest and latest['digest'] == digest:
                return {'revision':latest['revision'],'digest':digest,'unchanged':True}
            revision = latest['revision']+1 if latest else 1
            db.execute('INSERT INTO local_semantic_facts VALUES (?,?,?,?,?,?,?)',
                       (tenant,merchant,sku,revision,moment.astimezone(timezone.utc).isoformat(),encoded,digest))
        return {'revision':revision,'digest':digest,'unchanged':False}

    def resolve(self, *, tenant: str, merchant: str, sku: str,
                cutoff: datetime) -> dict | None:
        if cutoff.tzinfo is None or cutoff.utcoffset() is None:
            raise ValueError('catalog_cutoff_not_aware')
        try:
            with sqlite3.connect(f'file:{self.path}?mode=ro',uri=True) as db:
                db.row_factory = sqlite3.Row
                row = db.execute('''SELECT * FROM local_semantic_facts WHERE tenant=? AND merchant=?
                    AND sku=? AND recorded_at<=? ORDER BY recorded_at DESC, revision DESC LIMIT 1''',
                    (tenant,merchant,sku,cutoff.astimezone(timezone.utc).isoformat())).fetchone()
        except sqlite3.OperationalError as exc:
            if 'no such table' in str(exc):
                return None
            raise
        if row is None:
            return None
        facts = LocalProductFacts.model_validate_json(row['facts_json'])
        if hashlib.sha256(canonical(facts.model_dump(mode='json'))).hexdigest() != row['digest']:
            raise ValueError('semantic_fact_digest_mismatch')
        return {'facts':facts,'revision':row['revision'],'digest':row['digest'],
                'recorded_at':row['recorded_at'],'source':'server_controlled_local_simulation'}
