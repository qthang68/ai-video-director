"""V3 verified retry decision gate, deliberately fail-closed for paid providers.

This module records denial decisions and never invokes RetryManager.schedule.
Provider status observations alone cannot establish safe resubmission.
"""

from __future__ import annotations

from datetime import UTC, datetime

from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_provider_reconciliation import ProviderReconciliation
from orchestration.render_worker_lease import WorkerLeaseManager


class VerifiedRetryAuthorization:
    def __init__(self, repo: RenderJobRepository):
        self.repo = repo
        self.evidence = ProviderReconciliation(repo)
        WorkerLeaseManager(repo)
        RenderCostGuard(repo)
        with repo.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS retry_authorization_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL REFERENCES render_jobs(job_id),
                decision TEXT NOT NULL CHECK(decision='DENIED'),
                reason TEXT NOT NULL, evidence_id INTEGER,
                recorded_at TEXT NOT NULL)""")

    def evaluate(self, job_id: str) -> dict:
        """Audit a decision without changing job status, lease or reservation."""
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute(
                "SELECT * FROM render_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            if job is None:
                raise JobRepositoryError("Job not found")
            lease = db.execute(
                "SELECT 1 FROM render_job_leases WHERE job_id=?", (job_id,)
            ).fetchone()
            reservation = db.execute(
                "SELECT state FROM cost_reservations WHERE job_id=?", (job_id,)
            ).fetchone()
            evidence = db.execute(
                """SELECT evidence_id,observed_status,observed_at
                FROM provider_reconciliation_evidence WHERE job_id=? ORDER BY evidence_id DESC LIMIT 1""",
                (job_id,),
            ).fetchone()
            reasons = []
            if lease:
                reasons.append("outstanding lease")
            if not reservation or reservation["state"] != "RESERVED":
                reasons.append("missing active reservation")
            if not evidence:
                reasons.append("missing provider evidence")
            elif evidence["observed_status"] in (
                "UNKNOWN",
                "NOT_FOUND",
                "RUNNING",
                "SUCCEEDED",
            ):
                reasons.append("remote outcome not safely retryable")
            if not self.evidence.verify_chain(job_id):
                reasons.append("evidence integrity failure")
            # No trusted provider adapter/attempt identity or authenticated proof yet.
            reasons.append("authenticated attempt-level reconciliation unavailable")
            reason = "; ".join(reasons)
            timestamp = datetime.now(UTC).isoformat()
            db.execute(
                "INSERT INTO retry_authorization_audit(job_id,decision,reason,evidence_id,recorded_at) VALUES (?,?,?,?,?)",
                (
                    job_id,
                    "DENIED",
                    reason,
                    evidence["evidence_id"] if evidence else None,
                    timestamp,
                ),
            )
            return {"job_id": job_id, "authorized": False, "reason": reason}

    def audit(self, job_id: str) -> list[dict]:
        with self.repo.connection() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM retry_authorization_audit WHERE job_id=? ORDER BY id",
                    (job_id,),
                )
            ]
