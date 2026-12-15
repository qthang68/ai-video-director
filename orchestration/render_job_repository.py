"""V3.0-C1 SQLite job repository. No provider calls or background workers."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

STATES = frozenset(
    {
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
    }
)
TRANSITIONS = {
    "PENDING": {"QUEUED", "CANCELLED"},
    "QUEUED": {"SUBMITTING", "CANCELLED"},
    "SUBMITTING": {"RUNNING", "FAILED", "RETRY_WAITING"},
    "RUNNING": {"DOWNLOADING", "FAILED", "RETRY_WAITING"},
    "DOWNLOADING": {"VALIDATING", "FAILED", "RETRY_WAITING"},
    "VALIDATING": {"COMPLETED", "FAILED", "RETRY_WAITING"},
    "RETRY_WAITING": {"QUEUED", "FAILED", "CANCELLED"},
    "COMPLETED": set(),
    "FAILED": set(),
    "CANCELLED": set(),
}


class JobRepositoryError(ValueError):
    pass


def utcnow():
    return datetime.now(UTC).isoformat()


def fingerprint(payload: dict) -> str:
    if not isinstance(payload, dict):
        raise JobRepositoryError("Request payload must be an object")
    return hashlib.sha256(
        json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode()
    ).hexdigest()


class RenderJobRepository:
    def __init__(self, database: str | Path):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connection(self):
        con = sqlite3.connect(str(self.database), timeout=5)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=5000")
        con.execute("PRAGMA foreign_keys=ON")
        try:
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    def initialize(self):
        with self.connection() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript("""
                CREATE TABLE IF NOT EXISTS render_jobs (
                    job_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    scene_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    request_fingerprint TEXT NOT NULL UNIQUE,
                    request_json TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('PENDING','QUEUED','SUBMITTING','RUNNING','DOWNLOADING','VALIDATING','COMPLETED','RETRY_WAITING','FAILED','CANCELLED')),
                    priority INTEGER NOT NULL DEFAULT 100,
                    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK(attempt_count >= 0),
                    max_attempts INTEGER NOT NULL DEFAULT 3 CHECK(max_attempts > 0),
                    provider_job_id TEXT,
                    output_path TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    error_code TEXT,
                    error_message TEXT
                );
                CREATE INDEX IF NOT EXISTS ix_jobs_project ON render_jobs(project_id, created_at);
                CREATE INDEX IF NOT EXISTS ix_jobs_queue ON render_jobs(status, priority, created_at);
                CREATE TABLE IF NOT EXISTS render_job_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL REFERENCES render_jobs(job_id),
                    old_status TEXT,
                    new_status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    detail TEXT
                );
            """)

    def create_job(
        self,
        *,
        project_id: str,
        scene_id: str,
        provider: str,
        model: str,
        request: dict,
        priority: int = 100,
        max_attempts: int = 3,
    ) -> dict:
        if any(
            not isinstance(v, str) or not v.strip()
            for v in (project_id, scene_id, provider, model)
        ):
            raise JobRepositoryError("Project, scene, provider and model are required")
        if (
            type(priority) is not int
            or type(max_attempts) is not int
            or max_attempts < 1
        ):
            raise JobRepositoryError("Invalid priority or max_attempts")
        payload = {
            "project_id": project_id,
            "scene_id": scene_id,
            "provider": provider,
            "model": model,
            "request": request,
        }
        digest = fingerprint(payload)
        now = utcnow()
        with self.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            existing = con.execute(
                "SELECT * FROM render_jobs WHERE request_fingerprint=?", (digest,)
            ).fetchone()
            if existing:
                return dict(existing)
            job_id = str(uuid.uuid4())
            con.execute(
                """INSERT INTO render_jobs
                (job_id,project_id,scene_id,provider,model,request_fingerprint,request_json,status,priority,max_attempts,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,'PENDING',?,?,?,?)""",
                (
                    job_id,
                    project_id,
                    scene_id,
                    provider,
                    model,
                    digest,
                    json.dumps(payload, sort_keys=True, allow_nan=False),
                    priority,
                    max_attempts,
                    now,
                    now,
                ),
            )
            con.execute(
                "INSERT INTO render_job_events(job_id,old_status,new_status,created_at,detail) VALUES (?,NULL,'PENDING',?,?)",
                (job_id, now, "created"),
            )
            return dict(
                con.execute(
                    "SELECT * FROM render_jobs WHERE job_id=?", (job_id,)
                ).fetchone()
            )

    def get_job(self, job_id: str) -> dict | None:
        with self.connection() as con:
            row = con.execute(
                "SELECT * FROM render_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            return dict(row) if row else None

    def list_jobs(self, project_id: str, status: str | None = None) -> list[dict]:
        with self.connection() as con:
            if status is not None:
                if status not in STATES:
                    raise JobRepositoryError("Unknown status")
                rows = con.execute(
                    "SELECT * FROM render_jobs WHERE project_id=? AND status=? ORDER BY priority,created_at,job_id",
                    (project_id, status),
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM render_jobs WHERE project_id=? ORDER BY priority,created_at,job_id",
                    (project_id,),
                ).fetchall()
            return [dict(row) for row in rows]

    def transition(
        self,
        job_id: str,
        new_status: str,
        *,
        expected_status: str | None = None,
        detail: str = "",
    ) -> dict:
        if new_status not in STATES:
            raise JobRepositoryError("Unknown status")
        with self.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT * FROM render_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            if row is None:
                raise JobRepositoryError("Job not found")
            old = row["status"]
            if expected_status is not None and old != expected_status:
                raise JobRepositoryError(
                    f"State conflict: expected {expected_status}, found {old}"
                )
            if new_status not in TRANSITIONS[old]:
                raise JobRepositoryError(f"Illegal transition: {old} -> {new_status}")
            now = utcnow()
            con.execute(
                "UPDATE render_jobs SET status=?, updated_at=? WHERE job_id=?",
                (new_status, now, job_id),
            )
            con.execute(
                "INSERT INTO render_job_events(job_id,old_status,new_status,created_at,detail) VALUES (?,?,?,?,?)",
                (job_id, old, new_status, now, detail),
            )
            return dict(
                con.execute(
                    "SELECT * FROM render_jobs WHERE job_id=?", (job_id,)
                ).fetchone()
            )

    def events(self, job_id: str) -> list[dict]:
        with self.connection() as con:
            return [
                dict(row)
                for row in con.execute(
                    "SELECT * FROM render_job_events WHERE job_id=? ORDER BY event_id",
                    (job_id,),
                ).fetchall()
            ]
