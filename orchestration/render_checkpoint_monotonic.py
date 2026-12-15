"""
V3 Checkpoint Crash Safety & Monotonic Verification.

Mock/offline only.

Security:
- SQLite BEGIN IMMEDIATE for writer serialization.
- Atomic checkpoint replacement.
- Monotonic sequence verification.
- Fail-closed settlement authorization.
- No provider API calls.

Limitations:
- Local checkpoint is not independently immutable.
- SQLite and filesystem are not one atomic transaction.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from orchestration.render_billing_immutable_ledger import (
    GENESIS_HASH,
    ImmutableBillingLedger,
)
from orchestration.render_job_repository import JobRepositoryError


class MonotonicCheckpoint:
    def __init__(self, repo, checkpoint_path):
        self.repo = repo
        self.path = Path(checkpoint_path)
        self.ledger = ImmutableBillingLedger(repo)

        if self.path.suffix.lower() != ".json":
            raise JobRepositoryError("Checkpoint must be JSON")

        with repo.connection() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS
                checkpoint_monotonic_state (
                    checkpoint_path TEXT PRIMARY KEY,
                    sequence INTEGER NOT NULL,
                    event_hash TEXT NOT NULL
                )
                """
            )

    def _head(self, db):
        row = db.execute(
            """
            SELECT sequence, event_hash
            FROM billing_immutable_events
            ORDER BY sequence DESC
            LIMIT 1
            """
        ).fetchone()

        if row is None:
            return {
                "sequence": 0,
                "event_hash": GENESIS_HASH,
            }

        return dict(row)

    def _load(self):
        if not self.path.exists():
            return None

        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise JobRepositoryError("Invalid checkpoint") from exc

        if (
            not isinstance(payload, dict)
            or payload.get("version") != 1
            or type(payload.get("sequence")) is not int
            or payload["sequence"] < 0
            or not isinstance(payload.get("event_hash"), str)
            or len(payload["event_hash"]) != 64
        ):
            raise JobRepositoryError("Invalid checkpoint structure")

        return payload

    @staticmethod
    def _anchor(db, sequence):
        if sequence == 0:
            return GENESIS_HASH

        row = db.execute(
            """
            SELECT event_hash
            FROM billing_immutable_events
            WHERE sequence = ?
            """,
            (sequence,),
        ).fetchone()

        return row["event_hash"] if row else None

    def update(self):
        """
        Serialize checkpoint writers.

        Crash injection is intentionally implemented
        through a test-only subclass hook.
        """

        if not self.ledger.verify_chain():
            raise JobRepositoryError("Audit chain invalid")

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")

            head = self._head(db)
            previous = self._load()

            state = db.execute(
                """
                SELECT sequence, event_hash
                FROM checkpoint_monotonic_state
                WHERE checkpoint_path = ?
                """,
                (str(self.path.resolve()),),
            ).fetchone()

            if state:
                if state["sequence"] > head["sequence"]:
                    raise JobRepositoryError("Database rollback detected")

                if self._anchor(db, state["sequence"]) != state["event_hash"]:
                    raise JobRepositoryError("Monotonic state mismatch")

            if previous:
                if previous["sequence"] > head["sequence"]:
                    raise JobRepositoryError("Checkpoint ahead of database")

                if self._anchor(db, previous["sequence"]) != previous["event_hash"]:
                    raise JobRepositoryError("Checkpoint history mismatch")

            if state and previous:
                if previous["sequence"] < state["sequence"]:
                    raise JobRepositoryError("Checkpoint rollback detected")

            payload = {
                "version": 1,
                "sequence": head["sequence"],
                "event_hash": head["event_hash"],
            }

            fd, temporary = tempfile.mkstemp(
                prefix=".checkpoint_",
                suffix=".tmp",
                dir=self.path.parent,
            )

            try:
                with os.fdopen(
                    fd,
                    "w",
                    encoding="utf-8",
                ) as stream:
                    json.dump(payload, stream, sort_keys=True)
                    stream.flush()
                    os.fsync(stream.fileno())

                self._crash_hook("BEFORE_REPLACE")

                os.replace(temporary, self.path)

                self._crash_hook("AFTER_REPLACE")

                db.execute(
                    """
                    INSERT INTO checkpoint_monotonic_state
                    VALUES (?, ?, ?)
                    ON CONFLICT(checkpoint_path)
                    DO UPDATE SET
                        sequence = excluded.sequence,
                        event_hash = excluded.event_hash
                    """,
                    (
                        str(self.path.resolve()),
                        head["sequence"],
                        head["event_hash"],
                    ),
                )

            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)

            return payload

    def verify(self):
        """
        Read-only consistency verification.

        Never grants settlement authorization.
        """

        if not self.ledger.verify_chain():
            return {
                "verified": False,
                "safe_to_settle": False,
                "reason": "Audit chain invalid",
            }

        try:
            checkpoint = self._load()
        except JobRepositoryError as exc:
            return {
                "verified": False,
                "safe_to_settle": False,
                "reason": str(exc),
            }

        if checkpoint is None:
            return {
                "verified": False,
                "safe_to_settle": False,
                "reason": "Checkpoint missing",
            }

        with self.repo.connection() as db:
            head = self._head(db)

            state = db.execute(
                """
                SELECT sequence, event_hash
                FROM checkpoint_monotonic_state
                WHERE checkpoint_path = ?
                """,
                (str(self.path.resolve()),),
            ).fetchone()

            if checkpoint["sequence"] > head["sequence"]:
                reason = "Database rollback detected"

            elif self._anchor(db, checkpoint["sequence"]) != checkpoint["event_hash"]:
                reason = "Checkpoint hash mismatch"

            elif state and (
                checkpoint["sequence"] < state["sequence"]
                or self._anchor(db, state["sequence"]) != state["event_hash"]
            ):
                reason = "Monotonic checkpoint mismatch"

            else:
                reason = None

        return {
            "verified": reason is None,
            "safe_to_settle": False,
            "reason": reason,
        }

    def _crash_hook(self, point):
        """Overridden only by isolated crash tests."""
        return
