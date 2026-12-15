"""C4 fail-closed retry scheduler. No provider calls, no automatic requeue.
Install as orchestration/render_retry_manager.py.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_worker_lease import WorkerLeaseManager

RETRYABLE = frozenset(
    {"HTTP_429", "HTTP_500", "HTTP_502", "HTTP_503", "NETWORK_TRANSIENT"}
)
FATAL = frozenset({"AUTH", "INVALID_PROMPT", "PAYMENT_REQUIRED", "POLICY_REJECTED"})


class RetryManager:
    def __init__(self, repo: RenderJobRepository):
        self.repo = repo

        # Ensure worker lease table exists
        WorkerLeaseManager(repo)

        with repo.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS retry_schedule (
                job_id TEXT PRIMARY KEY REFERENCES render_jobs(job_id),
                next_retry_at TEXT NOT NULL, error_code TEXT NOT NULL,
                reconciliation_confirmed INTEGER NOT NULL CHECK(reconciliation_confirmed=1))""")

    def schedule(
        self,
        job_id: str,
        error_code: str,
        *,
        reconciled: bool = False,
        retry_after_seconds: int | None = None,
        jitter: float = 0.0,
    ):
        if error_code not in RETRYABLE:
            raise JobRepositoryError("Error not eligible for automatic retry")
        if reconciled is not True:
            raise JobRepositoryError("Provider reconciliation required before retry")
        if not 0 <= jitter <= 1:
            raise JobRepositoryError("Invalid jitter")
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT status,attempt_count,max_attempts FROM render_jobs WHERE job_id=?",
                (job_id,),
            ).fetchone()
            if not row or row["status"] not in (
                "SUBMITTING",
                "RUNNING",
                "DOWNLOADING",
                "VALIDATING",
            ):
                raise JobRepositoryError("Job is not retry-eligible")
            attempt = row["attempt_count"] + 1
            if attempt >= row["max_attempts"]:
                raise JobRepositoryError(
                    "Retry limit reached; manual failure handling required"
                )
            active = db.execute(
                "SELECT 1 FROM render_job_leases WHERE job_id=?", (job_id,)
            ).fetchone()
            if active:
                raise JobRepositoryError("Worker lease must be reconciled and released")
            base = max(30 * (2 ** (attempt - 1)), retry_after_seconds or 0)
            delay = base * (1 + jitter)
            timestamp = datetime.now(UTC).isoformat()
            due = (datetime.now(UTC) + timedelta(seconds=delay)).isoformat()
            db.execute(
                "UPDATE render_jobs SET status='RETRY_WAITING',attempt_count=?,updated_at=? WHERE job_id=?",
                (attempt, timestamp, job_id),
            )
            db.execute(
                """INSERT INTO retry_schedule VALUES (?,?,?,1) ON CONFLICT(job_id)
                DO UPDATE SET next_retry_at=excluded.next_retry_at,error_code=excluded.error_code""",
                (job_id, due, error_code),
            )
            db.execute(
                "INSERT INTO render_job_events(job_id,old_status,new_status,created_at,detail) VALUES (?,?,?,?,?)",
                (job_id, row["status"], "RETRY_WAITING", timestamp, error_code),
            )
            return due

    def due(self, at: datetime | None = None):
        at = at or datetime.now(UTC)
        with self.repo.connection() as db:
            return [
                dict(r)
                for r in db.execute(
                    """SELECT j.job_id,j.project_id,s.next_retry_at
                FROM retry_schedule s JOIN render_jobs j ON j.job_id=s.job_id
                WHERE j.status='RETRY_WAITING' AND s.next_retry_at<=? ORDER BY s.next_retry_at""",
                    (at.isoformat(),),
                )
            ]

    def requeue_due(self, job_id: str, *, at: datetime | None = None):
        at = at or datetime.now(UTC)
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT j.status,s.next_retry_at FROM render_jobs j JOIN retry_schedule s
                ON j.job_id=s.job_id WHERE j.job_id=?""",
                (job_id,),
            ).fetchone()
            if (
                not row
                or row["status"] != "RETRY_WAITING"
                or row["next_retry_at"] > at.isoformat()
            ):
                raise JobRepositoryError("Retry not due")
            if db.execute(
                "SELECT 1 FROM render_job_leases WHERE job_id=?", (job_id,)
            ).fetchone():
                raise JobRepositoryError("Outstanding worker lease")
            timestamp = datetime.now(UTC).isoformat()
            db.execute(
                "UPDATE render_jobs SET status='QUEUED',updated_at=? WHERE job_id=?",
                (timestamp, job_id),
            )
            db.execute("DELETE FROM retry_schedule WHERE job_id=?", (job_id,))
            db.execute(
                "INSERT INTO render_job_events(job_id,old_status,new_status,created_at,detail) VALUES (?,'RETRY_WAITING','QUEUED',?,'reconciled retry due')",
                (job_id, timestamp),
            )
