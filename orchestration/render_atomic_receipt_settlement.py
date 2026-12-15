"""
V3 Atomic Receipt Settlement.

Mock-only settlement with atomic receipt consumption.

Production billing remains fail-closed.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

from orchestration.render_billing_replay_guard import (
    BillingReplayGuard,
)
from orchestration.render_cost_guard import money
from orchestration.render_job_repository import (
    JobRepositoryError,
)
from orchestration.render_worker_lease import (
    WorkerLeaseManager,
)


def _crash_injection(point):
    """
    Test-only crash injection.

    Disabled unless explicitly enabled
    by the pytest subprocess environment.
    """

    enabled = os.environ.get("AIVIDEO_TEST_CRASH_ENABLED")

    target = os.environ.get("AIVIDEO_TEST_CRASH_POINT")

    if enabled != "1":
        return

    if target != point:
        return

    if os.environ.get("AIVIDEO_TEST_PROVIDER") != "mock":
        return

    os._exit(91)


class AtomicReceiptSettlement:
    def __init__(self, repo):
        self.repo = repo

        self.replay = BillingReplayGuard(repo)

        WorkerLeaseManager(repo)

        with repo.connection() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS
                atomic_receipt_settlement_audit (

                    job_id TEXT PRIMARY KEY,

                    attempt_id TEXT NOT NULL UNIQUE,

                    receipt_id TEXT NOT NULL UNIQUE,

                    evidence_id INTEGER NOT NULL UNIQUE,

                    amount TEXT NOT NULL,

                    recorded_at TEXT NOT NULL
                )
                """
            )

    def settle_mock(
        self,
        *,
        job_id,
        attempt_id,
        provider_job_id,
        receipt_id,
        evidence_id,
        actual_cost,
    ):

        amount = money(actual_cost)

        self.replay.validate_receipt_id(receipt_id)

        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")

            job = db.execute(
                """
                SELECT provider
                FROM render_jobs
                WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()

            attempt = db.execute(
                """
                SELECT *
                FROM render_attempts_v3
                WHERE attempt_id = ?
                """,
                (attempt_id,),
            ).fetchone()

            reservation = db.execute(
                """
                SELECT *
                FROM cost_reservations
                WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()

            evidence = db.execute(
                """
                SELECT *
                FROM billing_evidence_v3
                WHERE id = ?
                """,
                (evidence_id,),
            ).fetchone()

            if not job or job["provider"] != "mock":
                raise JobRepositoryError("Only mock provider supported")

            if (
                not attempt
                or attempt["job_id"] != job_id
                or attempt["provider"] != "mock"
                or attempt["provider_job_id"] != provider_job_id
            ):
                raise JobRepositoryError("Attempt identity mismatch")

            if (
                not evidence
                or evidence["attempt_id"] != attempt_id
                or evidence["source"] != "mock"
                or evidence["authenticated"] != 0
                or money(evidence["amount"]) != amount
            ):
                raise JobRepositoryError("Mock billing evidence mismatch")

            if not reservation or reservation["state"] != "RESERVED":
                raise JobRepositoryError("Active reservation required")

            if amount > money(reservation["reserved"]):
                raise JobRepositoryError("Actual cost exceeds reservation")

            lease = db.execute(
                """
                SELECT 1
                FROM render_job_leases
                WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()

            if lease:
                raise JobRepositoryError("Outstanding worker lease")

            self.replay.assert_unused(
                db,
                receipt_id,
                evidence_id,
            )

            now = datetime.now(UTC).isoformat()

            # All three writes share one transaction.

            cursor = db.execute(
                """
                UPDATE cost_reservations
                SET state = 'SETTLED',
                    actual = ?
                WHERE job_id = ?
                  AND state = 'RESERVED'
                """,
                (str(amount), job_id),
            )

            if cursor.rowcount != 1:
                raise JobRepositoryError("Settlement state changed")

            _crash_injection("AFTER_RESERVATION_UPDATE")

            BillingReplayGuard.consume_in_transaction(
                db,
                receipt_id=receipt_id,
                evidence_id=evidence_id,
                job_id=job_id,
                attempt_id=attempt_id,
            )

            _crash_injection("AFTER_RECEIPT_CONSUMPTION")

            db.execute(
                """
                INSERT INTO atomic_receipt_settlement_audit
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    attempt_id,
                    receipt_id,
                    evidence_id,
                    str(amount),
                    now,
                ),
            )

            _crash_injection("AFTER_AUDIT_INSERT")

        # Leaving the context manager commits
        # the transaction successfully.

        _crash_injection("AFTER_COMMIT")

        return {
            "settled": True,
            "receipt_consumed": True,
            "mode": "mock-only",
            "amount": str(amount),
        }
