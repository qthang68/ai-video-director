"""Fail-closed SQLite reconciliation decision audit with HMAC checkpoint.
Anchor and key require independent protection. No production authorization.
"""

import hashlib
import hmac
import json
import os
import sqlite3
import tempfile
from pathlib import Path


class AuditError(ValueError):
    pass


def _hash(prev, fields):
    return hashlib.sha256(
        (prev + json.dumps(fields, sort_keys=True, separators=(",", ":"))).encode()
    ).hexdigest()


class ReconciliationAudit:
    def __init__(self, database, anchor, key):
        if not isinstance(key, bytes) or len(key) < 32:
            raise AuditError("Invalid HMAC key")
        self.database = Path(database)
        self.anchor = Path(anchor)
        self.key = key
        with sqlite3.connect(self.database) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS decisions (seq INTEGER PRIMARY KEY, decision_id TEXT UNIQUE NOT NULL, reviewer TEXT NOT NULL, commit_sha TEXT NOT NULL, evidence_sha TEXT NOT NULL, decision TEXT NOT NULL, prev TEXT NOT NULL, digest TEXT NOT NULL)"
            )

    def _mac(self, seq, head):
        return hmac.new(self.key, f"{seq}:{head}".encode(), hashlib.sha256).hexdigest()

    def bootstrap(self):
        if self.anchor.exists():
            raise AuditError("Anchor exists")
        with sqlite3.connect(self.database) as db:
            if db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]:
                raise AuditError("Nonempty history")
        self._write_anchor(0, "0" * 64)

    def _write_anchor(self, seq, head):
        fd, name = tempfile.mkstemp(dir=self.anchor.parent, prefix=".audit-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"seq": seq, "head": head, "mac": self._mac(seq, head)}, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, self.anchor)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def inspect(self):
        with sqlite3.connect(self.database) as db:
            rows = db.execute(
                "SELECT seq,decision_id,reviewer,commit_sha,evidence_sha,decision,prev,digest FROM decisions ORDER BY seq"
            ).fetchall()
        head = "0" * 64
        for i, (
            seq,
            ident,
            reviewer,
            commit,
            evidence,
            decision,
            prev,
            value,
        ) in enumerate(rows, 1):
            fields = dict(
                decision_id=ident,
                reviewer=reviewer,
                commit_sha=commit,
                evidence_sha=evidence,
                decision=decision,
            )
            if seq != i or prev != head or _hash(head, fields) != value:
                raise AuditError("Audit tampering detected")
            head = value
        try:
            anchor = json.loads(self.anchor.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise AuditError("Anchor missing or invalid") from exc
        if (
            anchor.get("seq") != len(rows)
            or anchor.get("head") != head
            or not hmac.compare_digest(
                str(anchor.get("mac", "")), self._mac(len(rows), head)
            )
        ):
            raise AuditError("Audit deletion, rollback or pending checkpoint")
        return {"verified": True, "count": len(rows), "production_authorized": False}

    def record(self, *, decision_id, reviewer, commit_sha, evidence_sha, decision):
        if decision not in ("APPROVED", "REJECTED", "UNVERIFIED") or any(
            not isinstance(v, str) or not v.strip()
            for v in (decision_id, reviewer, commit_sha, evidence_sha)
        ):
            raise AuditError("Invalid decision")
        self.inspect()
        with sqlite3.connect(self.database, timeout=20) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT seq,digest FROM decisions ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            seq, head = row if row else (0, "0" * 64)
            fields = dict(
                decision_id=decision_id,
                reviewer=reviewer,
                commit_sha=commit_sha,
                evidence_sha=evidence_sha,
                decision=decision,
            )
            value = _hash(head, fields)
            try:
                db.execute(
                    "INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?)",
                    (
                        seq + 1,
                        decision_id,
                        reviewer,
                        commit_sha,
                        evidence_sha,
                        decision,
                        head,
                        value,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise AuditError("Decision replay") from exc
        self._write_anchor(seq + 1, value)
        return {"decision": decision, "production_authorized": False}
