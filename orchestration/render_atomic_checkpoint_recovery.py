"""Fail-closed checkpoint for SQLite audit chain. Not a distributed transaction."""

import json
import os
import sqlite3
import tempfile

from orchestration.render_replay_ledger_integrity import (
    LedgerIntegrityError,
    ReplayLedgerIntegrity,
    digest,
)


class AtomicCheckpointRecovery(ReplayLedgerIntegrity):
    def _snapshot(self):
        with sqlite3.connect(self.database) as db:
            rows = db.execute(
                "SELECT seq,identity,prev,hash FROM replay_audit ORDER BY seq"
            ).fetchall()
        head = "0" * 64
        for expected, (seq, identity, previous, value) in enumerate(rows, 1):
            if seq != expected or previous != head or value != digest(head, identity):
                raise LedgerIntegrityError("Chain altered")
            head = value
        return len(rows), head

    def _anchor(self):
        if not self.anchor.exists():
            raise LedgerIntegrityError("Anchor missing")
        try:
            record = json.loads(self.anchor.read_text(encoding="utf-8"))
            seq = record["seq"]
            head = record["head"]
            if (
                type(seq) is not int
                or seq < 0
                or not isinstance(head, str)
                or record.get("mac") != self._mac(seq, head)
            ):
                raise ValueError()
            return seq, head
        except (ValueError, KeyError, TypeError) as exc:
            raise LedgerIntegrityError("Anchor invalid") from exc

    def inspect_recovery(self):
        seq, head = self._snapshot()
        old_seq, old_head = self._anchor()
        if seq == old_seq and head == old_head:
            status = "CONSISTENT"
        elif seq > old_seq:
            status = "RECONCILIATION_REQUIRED"
        else:
            status = "TAMPER_OR_ROLLBACK"
        return {"status": status, "safe_to_settle": False, "sequence": seq}

    def atomic_anchor(self, seq, head):
        old_seq, _ = self._anchor()
        if seq < old_seq:
            raise LedgerIntegrityError("Non-monotonic checkpoint")
        content = json.dumps({"seq": seq, "head": head, "mac": self._mac(seq, head)})
        fd, name = tempfile.mkstemp(prefix=".anchor-", dir=self.anchor.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.anchor)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def reconcile(self):
        report = self.inspect_recovery()
        if report["status"] != "CONSISTENT":
            raise LedgerIntegrityError("Manual independent reconciliation required")
        return report
