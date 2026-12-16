"""Fail-closed paid-provider gate. No enable path in this release."""
from __future__ import annotations
import sqlite3
from pathlib import Path

class ProductionBlocked(PermissionError):
    pass

PAID_PROVIDERS = frozenset({'gemini', 'veo'})

class ProductionKillSwitch:
    def __init__(self, database):
        self.database = Path(database)
        with sqlite3.connect(self.database) as db:
            db.execute('CREATE TABLE IF NOT EXISTS kill_switch (id INTEGER PRIMARY KEY CHECK(id=1), disabled INTEGER NOT NULL CHECK(disabled=1))')
            db.execute('INSERT OR IGNORE INTO kill_switch VALUES (1,1)')

    def authorize(self, *, provider, evidence=None, checkpoint=None, attestation=None, budget=None, request=None):
        if not isinstance(provider,str) or not provider.strip():
            raise ProductionBlocked('Provider missing')
        if provider.lower() in PAID_PROVIDERS:
            try:
                with sqlite3.connect(f'file:{self.database.as_posix()}?mode=ro', uri=True, timeout=2) as db:
                    row=db.execute('SELECT disabled FROM kill_switch WHERE id=1').fetchone()
                if row != (1,):
                    raise ProductionBlocked('Kill switch invalid')
            except (sqlite3.Error, OSError) as exc:
                raise ProductionBlocked('Kill switch unavailable') from exc
            raise ProductionBlocked('Paid provider disabled by production kill switch')
        raise ProductionBlocked('Provider not explicitly authorized')

    def call(self, provider, operation, *args, **kwargs):
        self.authorize(provider=provider)
        # Deliberately unreachable: never call paid operations in this release.
        raise ProductionBlocked('No production execution path')
