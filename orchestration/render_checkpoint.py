"""C5 read-only recovery inspection and auditable reconciliation checkpoints.
No automatic requeue, remote API call, or provider submission.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_worker_lease import WorkerLeaseManager

ACTIVE = frozenset({"SUBMITTING", "RUNNING", "DOWNLOADING", "VALIDATING"})


class RenderCheckpoint:
    def __init__(self, repository: RenderJobRepository):
        self.repo = repository
        self.leases = WorkerLeaseManager(repository)
        with repository.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS render_recovery_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL REFERENCES render_jobs(job_id),
                event_type TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                detail TEXT NOT NULL
            )""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS ux_recovery_event
                ON render_recovery_events(job_id, event_type)""")

    def inspect(self, project_id: str | None = None) -> list[dict]:
        """Report expired leases; never change job status."""
        with self.repo.connection() as db:
            query = """SELECT j.job_id,j.project_id,j.scene_id,j.status,
                       j.provider_job_id,l.worker_id,l.expires_at
                       FROM render_job_leases l JOIN render_jobs j ON j.job_id=l.job_id
                       WHERE l.expires_at<=?"""
            args = [datetime.now(UTC).isoformat()]
            if project_id is not None:
                query += " AND j.project_id=?"
                args.append(project_id)
            query += " ORDER BY l.expires_at,j.job_id"
            rows = [dict(row) for row in db.execute(query, args)]
        for row in rows:
            row["action"] = (
                "RECONCILE_PROVIDER" if row["status"] in ACTIVE else "MANUAL_REVIEW"
            )
            row["safe_to_resubmit"] = False
        return rows

    def record_review_required(
        self, job_id: str, reason: str = "expired lease"
    ) -> bool:
        """Idempotently record a recovery alert, without changing render state."""
        if not isinstance(reason, str) or not reason.strip():
            raise JobRepositoryError("Reason required")
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT j.status,l.expires_at FROM render_jobs j
                JOIN render_job_leases l ON j.job_id=l.job_id WHERE j.job_id=?""",
                (job_id,),
            ).fetchone()
            if row is None:
                raise JobRepositoryError("Job has no lease")
            if row["status"] not in ACTIVE:
                raise JobRepositoryError("Job is not in active render state")
            if row["expires_at"] > datetime.now(UTC).isoformat():
                raise JobRepositoryError("Lease is not expired")
            cursor = db.execute(
                """INSERT OR IGNORE INTO render_recovery_events
                (job_id,event_type,recorded_at,detail) VALUES (?,?,?,?)""",
                (
                    job_id,
                    "RECONCILIATION_REQUIRED",
                    datetime.now(UTC).isoformat(),
                    json.dumps({"reason": reason, "safe_to_resubmit": False}),
                ),
            )
            return cursor.rowcount == 1

    def events(self, job_id: str) -> list[dict]:
        with self.repo.connection() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM render_recovery_events WHERE job_id=? ORDER BY id",
                    (job_id,),
                )
            ]
