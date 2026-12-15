"""Untrusted billing observations. Hashes detect accidental tampering, not authenticity."""

import hashlib
import json
from datetime import UTC, datetime

from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_cost_guard import money
from orchestration.render_job_repository import JobRepositoryError


class BillingEvidence:
    def __init__(self, repo):
        self.repo = repo
        RenderAttemptRepository(repo)
        with repo.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS billing_evidence_v3 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                attempt_id TEXT NOT NULL REFERENCES render_attempts_v3(attempt_id),
                amount TEXT NOT NULL, source TEXT NOT NULL, observed_at TEXT NOT NULL,
                payload_json TEXT NOT NULL, sha256 TEXT NOT NULL,
                authenticated INTEGER NOT NULL DEFAULT 0 CHECK(authenticated=0))""")

    def record_mock(self, attempt_id, amount, payload):
        amount = money(amount)
        if not isinstance(payload, dict):
            raise JobRepositoryError("Billing payload must be a dictionary")
        try:
            serialized = json.dumps(payload, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise JobRepositoryError("Invalid billing payload") from exc
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                "SELECT 1 FROM render_attempts_v3 WHERE attempt_id=?", (attempt_id,)
            ).fetchone():
                raise JobRepositoryError("Unknown attempt")
            observed_at = datetime.now(UTC).isoformat()
            material = json.dumps(
                [attempt_id, str(amount), "mock", observed_at, serialized]
            )
            digest = hashlib.sha256(material.encode()).hexdigest()
            cur = db.execute(
                """INSERT INTO billing_evidence_v3
                (attempt_id,amount,source,observed_at,payload_json,sha256,authenticated)
                VALUES (?,?,?,?,?,?,0)""",
                (attempt_id, str(amount), "mock", observed_at, serialized, digest),
            )
            return {"id": cur.lastrowid, "sha256": digest, "authenticated": False}
