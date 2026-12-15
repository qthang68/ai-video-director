"""
V3 Verified Settlement Gate.

Fail-closed billing authorization.

Mock evidence never authorizes paid settlement.

Receipt consumption is prohibited until
trusted provider billing verification exists.
"""

from __future__ import annotations

from datetime import UTC, datetime

from orchestration.render_attempt_repository import (
    RenderAttemptRepository,
)
from orchestration.render_billing_replay_guard import (
    BillingReplayGuard,
)
from orchestration.render_billing_verification import (
    BillingVerifier,
)
from orchestration.render_cost_guard import (
    RenderCostGuard,
    money,
)
from orchestration.render_job_repository import (
    JobRepositoryError,
)


class VerifiedSettlementGate:
    def __init__(self, repo):

        self.repo = repo

        RenderCostGuard(repo)

        RenderAttemptRepository(repo)

        self.replay = BillingReplayGuard(repo)

        self.verifier = BillingVerifier(repo)

        with repo.connection() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS
                verified_settlement_gate_audit (

                    id INTEGER PRIMARY KEY AUTOINCREMENT,

                    job_id TEXT NOT NULL,

                    attempt_id TEXT NOT NULL,

                    evidence_id INTEGER NOT NULL,

                    receipt_id TEXT NOT NULL,

                    decision TEXT NOT NULL
                        CHECK(decision = 'DENIED'),

                    reason TEXT NOT NULL,

                    recorded_at TEXT NOT NULL
                )
                """
            )

    def settle(
        self,
        job_id,
        attempt_id,
        evidence_id,
        receipt_id,
        actual_cost,
    ):

        amount = money(actual_cost)

        self.replay.validate_receipt_id(receipt_id)

        # Current verifier is fail-closed.
        verification = self.verifier.verify(
            evidence_id,
            attempt_id,
        )

        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")

            job = db.execute(
                """
                SELECT job_id, provider

                FROM render_jobs

                WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()

            if job is None:
                raise JobRepositoryError("Unknown render job")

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

            reasons = []

            # Check receipt replay.
            self.replay.assert_unused(
                db,
                receipt_id,
                evidence_id,
            )

            # Attempt identity.
            if (
                attempt is None
                or attempt["job_id"] != job_id
                or attempt["provider"] != job["provider"]
                or not attempt["provider_job_id"]
            ):
                reasons.append("Attempt identity mismatch")

            # Billing evidence identity.
            if evidence is None or evidence["attempt_id"] != attempt_id:
                reasons.append("Billing evidence mismatch")

            # Reservation.
            if reservation is None or reservation["state"] != "RESERVED":
                reasons.append("No active reservation")

            elif amount > money(reservation["reserved"]):
                reasons.append("Actual cost exceeds reservation")

            # Provider authentication.
            if not verification["verified"]:
                reasons.append("Provider billing not authenticated")

            # Mandatory fail-closed.
            reasons.append("Trusted settlement authorization unavailable")

            reason = "; ".join(reasons)

            now = datetime.now(UTC).isoformat()

            db.execute(
                """
                INSERT INTO verified_settlement_gate_audit (

                    job_id,
                    attempt_id,
                    evidence_id,
                    receipt_id,
                    decision,
                    reason,
                    recorded_at

                )

                VALUES (?, ?, ?, ?, 'DENIED', ?, ?)
                """,
                (
                    job_id,
                    attempt_id,
                    evidence_id,
                    receipt_id,
                    reason,
                    now,
                ),
            )

            # No reservation update.
            # No receipt consumption.
            # No provider calls.

            return {
                "job_id": job_id,
                "attempt_id": attempt_id,
                "receipt_id": receipt_id,
                "authorized": False,
                "settled": False,
                "receipt_consumed": False,
                "reason": reason,
            }

    def audit(self, job_id):

        with self.repo.connection() as db:
            rows = db.execute(
                """
                SELECT *

                FROM verified_settlement_gate_audit

                WHERE job_id = ?

                ORDER BY id
                """,
                (job_id,),
            ).fetchall()

        return [dict(row) for row in rows]
