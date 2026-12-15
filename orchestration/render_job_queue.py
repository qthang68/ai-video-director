"""V3.0-C2.1 Queue foundation: enqueue, priority/FIFO, project isolation, statistics.

No claim/lease or provider calls. Worker claiming belongs to C2.2.
"""

from __future__ import annotations

from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository


class RenderJobQueue:
    def __init__(self, repository: RenderJobRepository):
        self.repository = repository

    def enqueue(self, job_id: str) -> dict:
        """Idempotently queue a PENDING job; never requeue in-flight jobs."""
        job = self.repository.get_job(job_id)
        if job is None:
            raise JobRepositoryError("Job not found")
        if job["status"] == "QUEUED":
            return job
        if job["status"] != "PENDING":
            raise JobRepositoryError(f"Cannot enqueue job in {job['status']}")
        return self.repository.transition(
            job_id, "QUEUED", expected_status="PENDING", detail="enqueued"
        )

    def enqueue_project(self, project_id: str) -> list[dict]:
        """Queue pending jobs only; returns resulting jobs in priority/FIFO order."""
        if not isinstance(project_id, str) or not project_id.strip():
            raise JobRepositoryError("project_id is required")
        result = []
        for job in self.repository.list_jobs(project_id, "PENDING"):
            try:
                result.append(self.enqueue(job["job_id"]))
            except JobRepositoryError:
                # Another actor may have already enqueued it. Surface other failures.
                current = self.repository.get_job(job["job_id"])
                if current is None or current["status"] != "QUEUED":
                    raise
                result.append(current)
        return result

    def list_ready(self, project_id: str | None = None, limit: int = 100) -> list[dict]:
        """Read-only queue snapshot. Not safe for worker claims."""
        if type(limit) is not int or not 1 <= limit <= 10000:
            raise JobRepositoryError("limit must be 1..10000")
        with self.repository.connection() as con:
            if project_id is None:
                rows = con.execute(
                    """SELECT * FROM render_jobs WHERE status='QUEUED'
                    ORDER BY priority ASC, created_at ASC, job_id ASC LIMIT ?""",
                    (limit,),
                ).fetchall()
            else:
                rows = con.execute(
                    """SELECT * FROM render_jobs WHERE status='QUEUED' AND project_id=?
                    ORDER BY priority ASC, created_at ASC, job_id ASC LIMIT ?""",
                    (project_id, limit),
                ).fetchall()
            return [dict(row) for row in rows]

    def statistics(self, project_id: str | None = None) -> dict[str, int]:
        with self.repository.connection() as con:
            if project_id is None:
                rows = con.execute(
                    "SELECT status, COUNT(*) AS n FROM render_jobs GROUP BY status"
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT status, COUNT(*) AS n FROM render_jobs WHERE project_id=? GROUP BY status",
                    (project_id,),
                ).fetchall()
        counts = {
            state: 0
            for state in (
                "PENDING",
                "QUEUED",
                "SUBMITTING",
                "RUNNING",
                "DOWNLOADING",
                "VALIDATING",
                "COMPLETED",
                "RETRY_WAITING",
                "FAILED",
                "CANCELLED",
            )
        }
        counts.update({row["status"]: row["n"] for row in rows})
        counts["TOTAL"] = sum(counts.values())
        return counts
