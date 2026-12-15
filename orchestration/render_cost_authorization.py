"""Fail-closed cost settlement/release authorization for paid rendering.
Audit decisions only. Does NOT call RenderCostGuard.settle/release.
"""

from datetime import UTC, datetime

from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_cost_guard import RenderCostGuard, money
from orchestration.render_job_repository import JobRepositoryError
from orchestration.render_provider_reconciliation import ProviderReconciliation
from orchestration.render_worker_lease import WorkerLeaseManager


class CostAuthorization:
    def __init__(self, repo):
        self.repo = repo
        RenderCostGuard(repo)
        RenderAttemptRepository(repo)
        ProviderReconciliation(repo)
        WorkerLeaseManager(repo)
        with repo.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS cost_authorization_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL REFERENCES render_jobs(job_id),
                action TEXT NOT NULL CHECK(action IN ('SETTLE','RELEASE')),
                decision TEXT NOT NULL CHECK(decision='DENIED'),
                reason TEXT NOT NULL, recorded_at TEXT NOT NULL)""")

    def evaluate(self, job_id, action, *, attempt_id=None, actual_cost=None):
        if action not in ("SETTLE", "RELEASE"):
            raise JobRepositoryError("Unknown cost action")
        if action == "SETTLE":
            if actual_cost is None:
                raise JobRepositoryError("Actual cost required")
            money(actual_cost)
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute(
                "SELECT * FROM render_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            if job is None:
                raise JobRepositoryError("Unknown job")
            reservation = db.execute(
                "SELECT * FROM cost_reservations WHERE job_id=?", (job_id,)
            ).fetchone()
            attempt = (
                db.execute(
                    "SELECT * FROM render_attempts_v3 WHERE attempt_id=?", (attempt_id,)
                ).fetchone()
                if attempt_id
                else None
            )
            lease = db.execute(
                "SELECT 1 FROM render_job_leases WHERE job_id=?", (job_id,)
            ).fetchone()
            reasons = []
            if not reservation or reservation["state"] != "RESERVED":
                reasons.append("no active reservation")
            if not attempt or attempt["job_id"] != job_id:
                reasons.append("missing or mismatched attempt")
            if lease:
                reasons.append("outstanding worker lease")
            reasons.append("authenticated provider billing evidence unavailable")
            reason = "; ".join(reasons)
            db.execute(
                "INSERT INTO cost_authorization_audit(job_id,action,decision,reason,recorded_at) VALUES (?,?,?,?,?)",
                (job_id, action, "DENIED", reason, datetime.now(UTC).isoformat()),
            )
            return {
                "job_id": job_id,
                "action": action,
                "authorized": False,
                "reason": reason,
            }

    def audit(self, job_id):
        with self.repo.connection() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM cost_authorization_audit WHERE job_id=? ORDER BY id",
                    (job_id,),
                )
            ]
