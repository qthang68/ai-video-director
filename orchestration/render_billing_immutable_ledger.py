"""
V3 Immutable Billing Evidence Ledger.

SQLite append-only audit with SHA-256 hash chaining.

Security:
- No provider API calls.
- No settlement.
- No reservation release.
- No automatic recovery mutation.

Important:
Hash chains are tamper-evident, not tamper-proof.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
import traceback
from datetime import UTC, datetime

from orchestration.render_job_repository import (
    JobRepositoryError,
)

GENESIS_HASH = "0" * 64


def log_ledger_sqlite_error(exc, operation):
    """Log SQLite extended error information."""

    print(
        {
            "component": "ImmutableBillingLedger",
            "operation": operation,
            "pid": os.getpid(),
            "error": str(exc),
            "sqlite_errorcode": getattr(
                exc,
                "sqlite_errorcode",
                None,
            ),
            "sqlite_errorname": getattr(
                exc,
                "sqlite_errorname",
                None,
            ),
        },
        file=sys.stderr,
        flush=True,
    )

    traceback.print_exc(file=sys.stderr)


def canonical_json(payload):

    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def calculate_hash(
    sequence,
    event_key,
    event_type,
    payload_json,
    previous_hash,
):

    material = canonical_json(
        {
            "sequence": sequence,
            "event_key": event_key,
            "event_type": event_type,
            "payload_json": payload_json,
            "previous_hash": previous_hash,
        }
    )

    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class ImmutableBillingLedger:
    def __init__(self, repo):

        self.repo = repo
        try:
            with repo.connection() as db:
                db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS
                    billing_immutable_events (

                        sequence INTEGER PRIMARY KEY,

                        event_key TEXT NOT NULL UNIQUE,

                        event_type TEXT NOT NULL,

                        payload_json TEXT NOT NULL,

                        previous_hash TEXT NOT NULL,

                        event_hash TEXT NOT NULL,

                        created_at TEXT NOT NULL
                    )
                    """
                )

                # Prevent ordinary SQL updates and deletes.
                db.execute(
                    """
                    CREATE TRIGGER IF NOT EXISTS
                    billing_events_no_update

                    BEFORE UPDATE ON billing_immutable_events

                    BEGIN
                        SELECT RAISE(
                            ABORT,
                            'Billing audit events are append-only'
                        );
                    END
                    """
                )

                db.execute(
                    """
                    CREATE TRIGGER IF NOT EXISTS
                    billing_events_no_delete

                    BEFORE DELETE ON billing_immutable_events

                    BEGIN
                        SELECT RAISE(
                            ABORT,
                            'Billing audit events cannot be deleted'
                        );
                    END
                    """
                )
        except sqlite3.Error as exc:
            log_ledger_sqlite_error(
                exc,
                "ImmutableBillingLedger.__init__.SCHEMA_INIT",
            )
            raise

    def append(
        self,
        event_key,
        event_type,
        payload,
    ):

        if not isinstance(event_key, str) or not event_key.strip():
            raise JobRepositoryError("Event key required")

        if not isinstance(event_type, str) or not event_type.strip():
            raise JobRepositoryError("Event type required")

        if not isinstance(payload, dict):
            raise JobRepositoryError("Event payload must be a dictionary")

        serialized = canonical_json(payload)

        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")

            existing = db.execute(
                """
                SELECT *
                FROM billing_immutable_events
                WHERE event_key = ?
                """,
                (event_key,),
            ).fetchone()

            if existing:
                if (
                    existing["event_type"] != event_type
                    or existing["payload_json"] != serialized
                ):
                    raise JobRepositoryError("Conflicting immutable audit event")

                return {
                    "sequence": existing["sequence"],
                    "event_hash": existing["event_hash"],
                    "idempotent": True,
                }

            previous = db.execute(
                """
                SELECT sequence, event_hash
                FROM billing_immutable_events
                ORDER BY sequence DESC
                LIMIT 1
                """
            ).fetchone()

            if previous:
                sequence = previous["sequence"] + 1
                previous_hash = previous["event_hash"]

            else:
                sequence = 1
                previous_hash = GENESIS_HASH

            event_hash = calculate_hash(
                sequence,
                event_key,
                event_type,
                serialized,
                previous_hash,
            )

            now = datetime.now(UTC).isoformat()

            db.execute(
                """
                INSERT INTO billing_immutable_events (

                    sequence,
                    event_key,
                    event_type,
                    payload_json,
                    previous_hash,
                    event_hash,
                    created_at

                )

                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sequence,
                    event_key,
                    event_type,
                    serialized,
                    previous_hash,
                    event_hash,
                    now,
                ),
            )

            return {
                "sequence": sequence,
                "event_hash": event_hash,
                "idempotent": False,
            }

    def verify_chain(self):

        with self.repo.connection() as db:
            rows = db.execute(
                """
                SELECT *
                FROM billing_immutable_events
                ORDER BY sequence
                """
            ).fetchall()

        expected_sequence = 1
        previous_hash = GENESIS_HASH

        for row in rows:
            if row["sequence"] != expected_sequence:
                return False

            if row["previous_hash"] != previous_hash:
                return False

            expected_hash = calculate_hash(
                row["sequence"],
                row["event_key"],
                row["event_type"],
                row["payload_json"],
                row["previous_hash"],
            )

            if row["event_hash"] != expected_hash:
                return False

            previous_hash = row["event_hash"]
            expected_sequence += 1

        return True

    def history(self):

        with self.repo.connection() as db:
            rows = db.execute(
                """
                SELECT *
                FROM billing_immutable_events
                ORDER BY sequence
                """
            ).fetchall()

        return [dict(row) for row in rows]
