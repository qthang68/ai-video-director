"""
V3 Billing Replay Guard.

Prevents duplicate billing receipt consumption.

Important:
Receipt consumption must happen inside the same SQLite
transaction as an authorized settlement.

No provider API calls.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from orchestration.render_job_repository import (
    JobRepositoryError,
)


class BillingReplayGuard:
    def __init__(self, repo):
        self.repo = repo

        with repo.connection() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS
                billing_receipt_consumption (

                    receipt_id TEXT PRIMARY KEY,

                    evidence_id INTEGER NOT NULL UNIQUE,

                    job_id TEXT NOT NULL UNIQUE,

                    attempt_id TEXT NOT NULL UNIQUE,

                    consumed_at TEXT NOT NULL
                )
                """
            )

    @staticmethod
    def validate_receipt_id(receipt_id):

        if not isinstance(receipt_id, str) or not receipt_id.strip():
            raise JobRepositoryError("Receipt ID required")

        return receipt_id

    @staticmethod
    def assert_unused(
        db,
        receipt_id,
        evidence_id,
    ):

        BillingReplayGuard.validate_receipt_id(receipt_id)

        row = db.execute(
            """
            SELECT receipt_id
            FROM billing_receipt_consumption

            WHERE receipt_id = ?
               OR evidence_id = ?
            """,
            (
                receipt_id,
                evidence_id,
            ),
        ).fetchone()

        if row:
            raise JobRepositoryError("Billing receipt already consumed")

        return True

    @staticmethod
    def consume_in_transaction(
        db,
        *,
        receipt_id,
        evidence_id,
        job_id,
        attempt_id,
    ):
        """
        Internal transaction operation.

        Caller must already own a write transaction.

        This method does not authorize settlement.
        """

        if not db.in_transaction:
            raise JobRepositoryError("Active transaction required")

        BillingReplayGuard.assert_unused(
            db,
            receipt_id,
            evidence_id,
        )

        if not job_id or not attempt_id:
            raise JobRepositoryError("Job ID and Attempt ID required")

        now = datetime.now(UTC).isoformat()

        try:
            db.execute(
                """
                INSERT INTO billing_receipt_consumption (

                    receipt_id,
                    evidence_id,
                    job_id,
                    attempt_id,
                    consumed_at

                )

                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    receipt_id,
                    evidence_id,
                    job_id,
                    attempt_id,
                    now,
                ),
            )

        except sqlite3.IntegrityError as exc:
            raise JobRepositoryError("Duplicate billing consumption") from exc

    def is_consumed(self, receipt_id):

        self.validate_receipt_id(receipt_id)

        with self.repo.connection() as db:
            row = db.execute(
                """
                SELECT 1
                FROM billing_receipt_consumption
                WHERE receipt_id = ?
                """,
                (receipt_id,),
            ).fetchone()

        return row is not None

    def history(self, job_id):

        with self.repo.connection() as db:
            rows = db.execute(
                """
                SELECT *

                FROM billing_receipt_consumption

                WHERE job_id = ?

                ORDER BY consumed_at
                """,
                (job_id,),
            ).fetchall()

        return [dict(row) for row in rows]
