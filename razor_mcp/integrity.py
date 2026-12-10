"""Privileged, persistent pins for observed MCP tool definitions."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SERVER_ID = 'razor-local-firewall'
MANIFEST_VERSION = 1


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False).encode('utf-8')


def definitions(tools: list, *, server_id: str = SERVER_ID) -> dict[str, str]:
    result = {}
    for tool in tools:
        name = tool.name
        if name in result:
            raise ValueError('conflicting_tool_identity')
        body = tool.model_dump(mode='json', exclude_none=False)
        result[name] = hashlib.sha256(canonical({'manifest_version': MANIFEST_VERSION,
            'server_id': server_id, 'tool': body})).hexdigest()
    return result


class ToolPins:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        with self._db() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS mcp_tool_pins (
                server_id TEXT NOT NULL, tool_name TEXT NOT NULL,
                fingerprint TEXT NOT NULL, version INTEGER NOT NULL,
                PRIMARY KEY(server_id,tool_name))''')

    def _db(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.execute('PRAGMA busy_timeout=20000')
        return db

    def provision(self, *, firewall, admin_auth: tuple[str, str, str], tools: list,
                  server_id: str = SERVER_ID) -> dict[str, str]:
        firewall._actor(admin_auth, 'admin')
        expected = definitions(tools, server_id=server_id)
        if not expected:
            raise ValueError('empty_tool_manifest')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = dict(db.execute('SELECT tool_name,fingerprint FROM mcp_tool_pins WHERE server_id=?',
                                  (server_id,)).fetchall())
            if old:
                if old != expected:
                    raise ValueError('manifest_already_pinned')
                return old
            db.executemany('INSERT INTO mcp_tool_pins VALUES (?,?,?,?)',
                           [(server_id, name, digest, MANIFEST_VERSION)
                            for name, digest in expected.items()])
        return expected

    def check(self, tools: list, *, server_id: str = SERVER_ID) -> dict[str, str]:
        observed = definitions(tools, server_id=server_id)
        with self._db() as db:
            pinned = dict(db.execute('SELECT tool_name,fingerprint FROM mcp_tool_pins WHERE server_id=?',
                                     (server_id,)).fetchall())
        if not pinned or observed != pinned:
            raise ValueError('tool_manifest_mismatch')
        return pinned


class Observations:
    """Digest-only interaction metadata; no raw arguments or credentials."""
    def __init__(self, path: str | Path):
        self.path = Path(path)
        with sqlite3.connect(self.path) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS mcp_observations (
                observation_id TEXT PRIMARY KEY, session_id TEXT NOT NULL,
                server_id TEXT NOT NULL, tool_name TEXT NOT NULL,
                fingerprint TEXT NOT NULL, input_digest TEXT NOT NULL,
                output_digest TEXT NOT NULL, trust_class TEXT NOT NULL,
                operation_ref TEXT, observed_at TEXT NOT NULL)''')

    def record(self, *, session_id: str, server_id: str, tool_name: str,
               fingerprint: str, arguments: dict, result: object,
               trust_class: str, operation_ref: str | None = None) -> str:
        import uuid
        oid = uuid.uuid4().hex
        with sqlite3.connect(self.path, timeout=20) as db:
            db.execute('INSERT INTO mcp_observations VALUES (?,?,?,?,?,?,?,?,?,?)',
                       (oid, session_id, server_id, tool_name, fingerprint,
                        hashlib.sha256(canonical(arguments)).hexdigest(),
                        hashlib.sha256(canonical(result)).hexdigest(), trust_class,
                        operation_ref, datetime.now(timezone.utc).isoformat()))
        return oid
