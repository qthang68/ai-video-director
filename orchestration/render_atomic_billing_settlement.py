"""Atomic mock-only settlement test harness. Never use for paid providers.
Direct RenderCostGuard.settle/release remain locked. SQLite transaction includes audit.
"""

from datetime import UTC, datetime

from orchestration.render_cost_guard import money
from orchestration.render_job_repository import JobRepositoryError
from orchestration.render_trusted_billing_adapter import MockBillingReceipt
from orchestration.render_worker_lease import WorkerLeaseManager


class AtomicMockBillingSettlement:
    def __init__(self, repo):
        self.repo = repo

        # Initialize Worker Lease schema
        WorkerLeaseManager(repo)

        with repo.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS mock_settlement_audit (
                job_id TEXT PRIMARY KEY REFERENCES render_jobs(job_id),
                attempt_id TEXT NOT NULL UNIQUE,
                amount TEXT NOT NULL, recorded_at TEXT NOT NULL)""")

    def settle(self, job_id, receipt):
        if type(receipt) is not MockBillingReceipt or receipt.source != "mock":
            raise JobRepositoryError("Only mock receipts supported")
        amount = money(receipt.amount)
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute(
                "SELECT provider FROM render_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            attempt = db.execute(
                "SELECT * FROM render_attempts_v3 WHERE attempt_id=?",
                (receipt.attempt_id,),
            ).fetchone()
            reserve = db.execute(
                "SELECT * FROM cost_reservations WHERE job_id=?", (job_id,)
            ).fetchone()
            if (
                not job
                or job["provider"] != "mock"
                or not attempt
                or attempt["job_id"] != job_id
                or attempt["provider"] != "mock"
                or attempt["provider_job_id"] != receipt.provider_job_id
            ):
                raise JobRepositoryError("Mock receipt identity mismatch")
            if (
                not reserve
                or reserve["state"] != "RESERVED"
                or amount > money(reserve["reserved"])
            ):
                raise JobRepositoryError(
                    "Reservation unavailable or amount exceeds limit"
                )
            if db.execute(
                "SELECT 1 FROM render_job_leases WHERE job_id=?", (job_id,)
            ).fetchone():
                raise JobRepositoryError("Outstanding worker lease")
            db.execute(
                "UPDATE cost_reservations SET state='SETTLED',actual=? WHERE job_id=? AND state='RESERVED'",
                (str(amount), job_id),
            )
            db.execute(
                "INSERT INTO mock_settlement_audit VALUES (?,?,?,?)",
                (
                    job_id,
                    receipt.attempt_id,
                    str(amount),
                    datetime.now(UTC).isoformat(),
                ),
            )
            return {"settled": True, "mode": "mock-only", "amount": str(amount)}
