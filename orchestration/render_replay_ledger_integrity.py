"""Append-only replay audit chain with externally pinned HMAC anchor.
The anchor file must be stored/protected outside the SQLite trust boundary.
"""

import hashlib
import hmac
import json
import sqlite3
from pathlib import Path


class LedgerIntegrityError(ValueError):
    pass


def digest(previous, identity):
    return hashlib.sha256(
        json.dumps([previous, identity], separators=(",", ":")).encode()
    ).hexdigest()


class ReplayLedgerIntegrity:
    def __init__(self, database, anchor, secret):
        if not isinstance(secret, bytes) or len(secret) < 32:
            raise ValueError("32-byte secret required")
        self.database = Path(database)
        self.anchor = Path(anchor)
        self.secret = secret
        with sqlite3.connect(self.database) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS replay_audit (seq INTEGER PRIMARY KEY, identity TEXT NOT NULL UNIQUE, prev TEXT NOT NULL, hash TEXT NOT NULL)"
            )

    def _mac(self, seq, head):
        return hmac.new(
            self.secret, f"{seq}:{head}".encode(), hashlib.sha256
        ).hexdigest()

    def inspect(self):
        with sqlite3.connect(self.database) as db:
            rows = db.execute(
                "SELECT seq,identity,prev,hash FROM replay_audit ORDER BY seq"
            ).fetchall()
        head = "0" * 64
        for expected, (seq, identity, previous, value) in enumerate(rows, 1):
            if seq != expected or previous != head or value != digest(head, identity):
                raise LedgerIntegrityError("Chain altered")
            head = value
        if not self.anchor.exists():
            raise LedgerIntegrityError("External anchor missing")
        record = json.loads(self.anchor.read_text(encoding="utf-8"))
        if (
            record.get("seq") != len(rows)
            or record.get("head") != head
            or not hmac.compare_digest(
                str(record.get("mac", "")), self._mac(len(rows), head)
            )
        ):
            raise LedgerIntegrityError("Anchor mismatch or rollback")
        return {
            "verified": True,
            "sequence": len(rows),
            "head": head,
            "production_authorized": False,
        }

    def bootstrap(self):
        if self.anchor.exists():
            raise LedgerIntegrityError("Anchor already exists")
        with sqlite3.connect(self.database) as db:
            if db.execute("SELECT COUNT(*) FROM replay_audit").fetchone()[0]:
                raise LedgerIntegrityError("Cannot bootstrap nonempty history")
        self.anchor.write_text(
            json.dumps({"seq": 0, "head": "0" * 64, "mac": self._mac(0, "0" * 64)}),
            encoding="utf-8",
        )

    def append(self, identity):
        self.inspect()
        with sqlite3.connect(self.database) as db:
            db.execute("BEGIN IMMEDIATE")
            seq, head = db.execute(
                "SELECT seq,hash FROM replay_audit ORDER BY seq DESC LIMIT 1"
            ).fetchone() or (0, "0" * 64)
            value = digest(head, identity)
            db.execute(
                "INSERT INTO replay_audit VALUES (?,?,?,?)",
                (seq + 1, identity, head, value),
            )
        # Crash between commit and anchor update is deliberately fail-closed.
        self.anchor.write_text(
            json.dumps(
                {"seq": seq + 1, "head": value, "mac": self._mac(seq + 1, value)}
            ),
            encoding="utf-8",
        )
        return seq + 1
