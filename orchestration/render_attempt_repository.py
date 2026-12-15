"""V3 render attempt identity ledger. SQLite only; no provider submissions."""

import sqlite3
import uuid
from datetime import UTC, datetime

from orchestration.render_job_repository import JobRepositoryError


def timestamp():
    return datetime.now(UTC).isoformat()


class RenderAttemptRepository:
    def __init__(self, repo):
        self.repo = repo
        with repo.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS render_attempts_v3 (
                attempt_id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES render_jobs(job_id),
                provider TEXT NOT NULL, provider_job_id TEXT,
                state TEXT NOT NULL CHECK(state IN ('CREATED','SUBMITTED','UNKNOWN','SUCCEEDED','FAILED','CANCELLED')),
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS ux_attempt_remote ON render_attempts_v3(provider,provider_job_id) WHERE provider_job_id IS NOT NULL"
            )
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS ux_attempt_active ON render_attempts_v3(job_id) WHERE state IN ('CREATED','SUBMITTED','UNKNOWN')"
            )

    def create(self, job_id):
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute(
                "SELECT provider FROM render_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            if not job:
                raise JobRepositoryError("Unknown job")
            aid = str(uuid.uuid4())
            t = timestamp()
            try:
                db.execute(
                    "INSERT INTO render_attempts_v3 VALUES (?,?,?,?,?,?,?)",
                    (aid, job_id, job["provider"], None, "CREATED", t, t),
                )
            except sqlite3.IntegrityError as exc:
                raise JobRepositoryError("Active attempt already exists") from exc
            return aid

    def bind_remote(self, attempt_id, provider_job_id):
        if not isinstance(provider_job_id, str) or not provider_job_id.strip():
            raise JobRepositoryError("Remote ID required")
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM render_attempts_v3 WHERE attempt_id=?", (attempt_id,)
            ).fetchone()
            if (
                not row
                or row["state"] not in ("CREATED", "SUBMITTED")
                or (
                    row["provider_job_id"] and row["provider_job_id"] != provider_job_id
                )
            ):
                raise JobRepositoryError("Attempt cannot bind remote ID")
            try:
                db.execute(
                    "UPDATE render_attempts_v3 SET provider_job_id=?,state='SUBMITTED',updated_at=? WHERE attempt_id=?",
                    (provider_job_id, timestamp(), attempt_id),
                )
            except sqlite3.IntegrityError as exc:
                raise JobRepositoryError("Remote ID already bound") from exc

    def get(self, attempt_id):
        with self.repo.connection() as db:
            row = db.execute(
                "SELECT * FROM render_attempts_v3 WHERE attempt_id=?", (attempt_id,)
            ).fetchone()
            return dict(row) if row else None
