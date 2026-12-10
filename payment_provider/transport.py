"""Persistent offline provider emulator. This module has no network client."""
import json
import sqlite3
import uuid
from pathlib import Path
from .adapter import digest


class FixtureResponse:
    def __init__(self,body,status=200):self.body=body;self.status_code=status;self.content=b'fixture';self.text='offline fixture'
    def json(self):return self.body


class OfflineTransport:
    def __init__(self,path):
        self.path=Path(path)
        with self.db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS offline_payouts (idem TEXT PRIMARY KEY,request_digest TEXT,request_json TEXT,
                provider_id TEXT UNIQUE,status TEXT,effect_id TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS offline_transport_calls (sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                method TEXT,path TEXT,idem TEXT,result TEXT);
            CREATE TABLE IF NOT EXISTS offline_transport_plans (idem TEXT PRIMARY KEY,plan TEXT);
            ''')
    def db(self):
        db=sqlite3.connect(self.path,timeout=20);db.row_factory=sqlite3.Row;return db
    def plan(self,key,value):
        if value not in ('processing','processed','timeout_after_accept','timeout_before_accept','auth_error','rate_limit'):
            raise ValueError('unsupported_offline_plan')
        with self.db() as db:db.execute('INSERT OR REPLACE INTO offline_transport_plans VALUES (?,?)',(key,value))
    def request(self,method,path,*,headers=None,json=None,**kwargs):
        # Only a fixed relative payout endpoint exists. URLs can never reach a socket.
        if method!='POST' or path!='/v1/payouts':raise ValueError('offline_endpoint_unsupported')
        key=(headers or {}).get('X-Payout-Idempotency','')
        try: parsed=uuid.UUID(key)
        except (ValueError,TypeError,AttributeError):raise ValueError('invalid_payout_idempotency_key')
        if str(parsed)!=key:raise ValueError('noncanonical_idempotency_key')
        request=json
        encoded=__import__('json').dumps(request,sort_keys=True,separators=(',',':'))
        conflict=False
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            plan=db.execute('SELECT plan FROM offline_transport_plans WHERE idem=?',(key,)).fetchone()
            plan=plan[0] if plan else 'processing'
            db.execute('INSERT INTO offline_transport_calls(method,path,idem,result) VALUES (?,?,?,?)',(method,path,key,plan))
            if plan in ('timeout_before_accept','auth_error','rate_limit'):
                result=None
            else:
                row=db.execute('SELECT * FROM offline_payouts WHERE idem=?',(key,)).fetchone()
                if row and row['request_digest']!=digest(request):
                    conflict=True
                    db.execute("UPDATE offline_transport_calls SET result='IDEMPOTENCY_CONFLICT' WHERE sequence=last_insert_rowid()")
                if row is None:
                    status='processed' if plan=='processed' else 'processing'
                    db.execute('INSERT INTO offline_payouts VALUES (?,?,?,?,?,?)',
                        (key,digest(request),encoded,'pout_fixture'+uuid.uuid4().hex,status,uuid.uuid4().hex if status=='processed' else None))
                result=self._entity(db.execute('SELECT * FROM offline_payouts WHERE idem=?',(key,)).fetchone())
        if conflict:raise ValueError('offline_idempotency_conflict')
        if plan.startswith('timeout_'):raise TimeoutError('offline_transport_ambiguous_timeout')
        if plan=='auth_error':return FixtureResponse({'error':'offline_authentication_failure'},401)
        if plan=='rate_limit':return FixtureResponse({'error':'offline_rate_limit'},429)
        return FixtureResponse(result)
    @staticmethod
    def _entity(row):
        request=json.loads(row['request_json'])
        return {**request,'id':row['provider_id'],'entity':'payout','status':row['status'],'fees':0,'tax':0}
    def lookup(self,provider_id):
        with self.db() as db:
            row=db.execute('SELECT * FROM offline_payouts WHERE provider_id=?',(provider_id,)).fetchone()
            db.execute('INSERT INTO offline_transport_calls(method,path,idem,result) VALUES (?,?,?,?)',
                ('GET','/v1/payouts/'+provider_id,row['idem'] if row else None,'OFFLINE_STATUS_LOOKUP'))
        return self._entity(row) if row else None
    def set_status(self,key,status):
        if status not in ('pending','queued','scheduled','processing','processed','failed','reversed','cancelled','rejected'):
            raise ValueError('invalid_offline_status')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM offline_payouts WHERE idem=?',(key,)).fetchone()
            if row is None:raise ValueError('offline_payout_missing')
            effect=row['effect_id'] or (uuid.uuid4().hex if status=='processed' else None)
            db.execute('UPDATE offline_payouts SET status=?,effect_id=? WHERE idem=?',(status,effect,key))
            return self._entity(db.execute('SELECT * FROM offline_payouts WHERE idem=?',(key,)).fetchone())
    def counts(self):
        with self.db() as db:
            return {'transport_calls':db.execute('SELECT count(*) FROM offline_transport_calls').fetchone()[0],
                'dispatch_calls':db.execute("SELECT count(*) FROM offline_transport_calls WHERE method='POST'").fetchone()[0],
                'status_lookups':db.execute("SELECT count(*) FROM offline_transport_calls WHERE method='GET'").fetchone()[0],
                'unique_payouts':db.execute('SELECT count(*) FROM offline_payouts').fetchone()[0],
                'unique_effects':db.execute('SELECT count(*) FROM offline_payouts WHERE effect_id IS NOT NULL').fetchone()[0],
                'external_network_calls':0}
