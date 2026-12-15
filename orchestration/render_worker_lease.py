"""C2.2 atomic SQLite job claim, fenced leases and heartbeat. No provider calls.
Install as orchestration/render_worker_lease.py.
Expired leases are ONLY reported, never automatically requeued.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository


def now():
    return datetime.now(UTC)


class WorkerLeaseManager:
    def __init__(self, repository: RenderJobRepository):
        self.repo = repository
        with repository.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS render_job_leases (
                job_id TEXT PRIMARY KEY REFERENCES render_jobs(job_id),
                worker_id TEXT NOT NULL,
                lease_token TEXT NOT NULL,
                acquired_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            )""")

    def claim_next(
        self, worker_id: str, project_id: str | None = None, lease_seconds: int = 90
    ):
        if not isinstance(worker_id, str) or not worker_id.strip():
            raise JobRepositoryError("worker_id required")
        if type(lease_seconds) is not int or not 1 <= lease_seconds <= 3600:
            raise JobRepositoryError("lease_seconds must be 1..3600")
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            query = """SELECT j.* FROM render_jobs j LEFT JOIN render_job_leases l ON l.job_id=j.job_id
                WHERE j.status='QUEUED' AND l.job_id IS NULL"""
            args = []
            if project_id is not None:
                query += " AND j.project_id=?"
                args.append(project_id)
            query += " ORDER BY j.priority, j.created_at, j.job_id LIMIT 1"
            row = db.execute(query, args).fetchone()
            if row is None:
                return None
            instant = now()
            token = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO render_job_leases VALUES (?,?,?,?,?)",
                (
                    row["job_id"],
                    worker_id,
                    token,
                    instant.isoformat(),
                    (instant + timedelta(seconds=lease_seconds)).isoformat(),
                ),
            )
            db.execute(
                "UPDATE render_jobs SET status='SUBMITTING', updated_at=? WHERE job_id=? AND status='QUEUED'",
                (instant.isoformat(), row["job_id"]),
            )
            db.execute(
                "INSERT INTO render_job_events(job_id,old_status,new_status,created_at,detail) VALUES (?,'QUEUED','SUBMITTING',?,?)",
                (row["job_id"], instant.isoformat(), "claimed"),
            )
            return {
                "job_id": row["job_id"],
                "worker_id": worker_id,
                "lease_token": token,
                "expires_at": (instant + timedelta(seconds=lease_seconds)).isoformat(),
            }

    def heartbeat(self, job_id: str, token: str, lease_seconds: int = 90):
        if type(lease_seconds) is not int or not 1 <= lease_seconds <= 3600:
            raise JobRepositoryError("Invalid lease duration")
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM render_job_leases WHERE job_id=?", (job_id,)
            ).fetchone()
            instant = now()
            if (
                not row
                or not secrets.compare_digest(row["lease_token"], token)
                or datetime.fromisoformat(row["expires_at"]) <= instant
            ):
                raise JobRepositoryError("Invalid or expired lease")
            status = db.execute(
                "SELECT status FROM render_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            if not status or status["status"] not in (
                "SUBMITTING",
                "RUNNING",
                "DOWNLOADING",
                "VALIDATING",
            ):
                raise JobRepositoryError("Job not active")
            expiry = (instant + timedelta(seconds=lease_seconds)).isoformat()
            db.execute(
                "UPDATE render_job_leases SET expires_at=? WHERE job_id=?",
                (expiry, job_id),
            )
            return expiry

    def expired(self):
        with self.repo.connection() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM render_job_leases WHERE expires_at<=? ORDER BY expires_at",
                    (now().isoformat(),),
                ).fetchall()
            ]

    def release(self, job_id: str, token: str):
        """Remove lease only; does not alter job status or resubmit to provider."""
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT lease_token FROM render_job_leases WHERE job_id=?", (job_id,)
            ).fetchone()
            if not row or not secrets.compare_digest(row["lease_token"], token):
                raise JobRepositoryError("Invalid lease token")
            db.execute("DELETE FROM render_job_leases WHERE job_id=?", (job_id,))
