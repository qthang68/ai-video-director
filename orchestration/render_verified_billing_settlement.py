"""Fail-closed verified billing settlement boundary.
No production verifier is configured. Mock billing cannot authorize mutation.
"""

from __future__ import annotations

from datetime import UTC, datetime

from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_billing_evidence import BillingEvidence
from orchestration.render_cost_guard import RenderCostGuard, money
from orchestration.render_job_repository import JobRepositoryError


class VerifiedBillingSettlement:
    def __init__(self, repo):
        self.repo = repo
        RenderCostGuard(repo)
        RenderAttemptRepository(repo)
        BillingEvidence(repo)
        with repo.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS verified_billing_settlement_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL REFERENCES render_jobs(job_id),
                attempt_id TEXT NOT NULL,
                evidence_id INTEGER,
                decision TEXT NOT NULL CHECK(decision='DENIED'),
                reason TEXT NOT NULL, recorded_at TEXT NOT NULL)""")

    def settle(self, job_id, attempt_id, evidence_id, actual_cost):
        actual = money(actual_cost)
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute(
                "SELECT job_id,provider FROM render_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            if job is None:
                raise JobRepositoryError("Unknown job")
            attempt = db.execute(
                "SELECT * FROM render_attempts_v3 WHERE attempt_id=?", (attempt_id,)
            ).fetchone()
            evidence = db.execute(
                "SELECT * FROM billing_evidence_v3 WHERE id=?", (evidence_id,)
            ).fetchone()
            reservation = db.execute(
                "SELECT * FROM cost_reservations WHERE job_id=?", (job_id,)
            ).fetchone()
            reasons = []
            if (
                not attempt
                or attempt["job_id"] != job_id
                or attempt["provider"] != job["provider"]
            ):
                reasons.append("attempt mismatch")
            if not evidence or evidence["attempt_id"] != attempt_id:
                reasons.append("billing evidence mismatch")
            elif evidence["authenticated"] != 1 or evidence["source"] == "mock":
                reasons.append("billing evidence not authenticated")
            if not reservation or reservation["state"] != "RESERVED":
                reasons.append("no active reservation")
            elif actual > money(reservation["reserved"]):
                reasons.append("cost exceeds reservation")
            # No trusted provider billing verifier exists yet; never authorize.
            reasons.append("trusted provider billing verifier unavailable")
            reason = "; ".join(reasons)
            db.execute(
                """INSERT INTO verified_billing_settlement_audit
                (job_id,attempt_id,evidence_id,decision,reason,recorded_at)
                VALUES (?,?,?,'DENIED',?,?)""",
                (
                    job_id,
                    attempt_id,
                    evidence_id,
                    reason,
                    datetime.now(UTC).isoformat(),
                ),
            )
            return {"authorized": False, "settled": False, "reason": reason}
