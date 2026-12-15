"""C3.1 atomic claim gated by a pre-existing confirmed cost reservation.
Install as orchestration/render_atomic_claim.py. No provider calls.
"""

import secrets
from datetime import UTC, datetime, timedelta

from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_worker_lease import WorkerLeaseManager


class AtomicReservedClaim:
    def __init__(self, repo: RenderJobRepository):
        self.repo = repo
        WorkerLeaseManager(repo)
        RenderCostGuard(repo)

    def claim_next(
        self, worker_id: str, project_id: str | None = None, lease_seconds: int = 90
    ):
        if not isinstance(worker_id, str) or not worker_id.strip():
            raise JobRepositoryError("worker_id required")
        if type(lease_seconds) is not int or not 1 <= lease_seconds <= 3600:
            raise JobRepositoryError("Invalid lease duration")
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            query = """SELECT j.job_id FROM render_jobs j
                JOIN cost_reservations c ON c.job_id=j.job_id
                LEFT JOIN render_job_leases l ON l.job_id=j.job_id
                WHERE j.status='QUEUED' AND c.state='RESERVED' AND l.job_id IS NULL"""
            args = []
            if project_id is not None:
                query += " AND j.project_id=?"
                args.append(project_id)
            query += " ORDER BY j.priority,j.created_at,j.job_id LIMIT 1"
            row = db.execute(query, args).fetchone()
            if row is None:
                return None
            instant = datetime.now(UTC)
            token = secrets.token_urlsafe(32)
            expiry = (instant + timedelta(seconds=lease_seconds)).isoformat()
            db.execute(
                "INSERT INTO render_job_leases VALUES (?,?,?,?,?)",
                (row["job_id"], worker_id, token, instant.isoformat(), expiry),
            )
            updated = db.execute(
                "UPDATE render_jobs SET status='SUBMITTING',updated_at=? WHERE job_id=? AND status='QUEUED'",
                (instant.isoformat(), row["job_id"]),
            )
            if updated.rowcount != 1:
                raise JobRepositoryError("Atomic claim conflict")
            db.execute(
                "INSERT INTO render_job_events(job_id,old_status,new_status,created_at,detail) VALUES (?,'QUEUED','SUBMITTING',?,'reserved atomic claim')",
                (row["job_id"], instant.isoformat()),
            )
            return {
                "job_id": row["job_id"],
                "worker_id": worker_id,
                "lease_token": token,
                "expires_at": expiry,
            }
