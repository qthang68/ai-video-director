"""Fail-closed attempt recovery inspection and audit. No resubmission."""

import json
from datetime import UTC, datetime

from orchestration.render_attempt_lifecycle import AttemptLifecycle
from orchestration.render_checkpoint import RenderCheckpoint
from orchestration.render_job_repository import JobRepositoryError


class AttemptRecovery:
    def __init__(self, repo):
        self.repo = repo
        self.lifecycle = AttemptLifecycle(repo)
        self.checkpoint = RenderCheckpoint(repo)
        with repo.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS attempt_recovery_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                attempt_id TEXT NOT NULL REFERENCES render_attempts_v3(attempt_id),
                action TEXT NOT NULL, detail TEXT NOT NULL, recorded_at TEXT NOT NULL)""")

    def inspect(self, attempt_id):
        attempt = self.lifecycle.attempts.get(attempt_id)
        if attempt is None:
            raise JobRepositoryError("Unknown attempt")
        job = self.repo.get_job(attempt["job_id"])
        evidence = self.lifecycle.inspect_evidence(attempt_id)
        expired = any(
            x["job_id"] == attempt["job_id"]
            for x in self.checkpoint.inspect(job["project_id"])
        )
        unresolved = evidence["unresolved"]
        reasons = []
        if expired:
            reasons.append("EXPIRED_LEASE")
        if unresolved:
            reasons.append("UNRESOLVED_ATTEMPT")
        if not evidence["fresh"]:
            reasons.append("MISSING_OR_STALE_EVIDENCE")
        if not evidence["chain_valid"]:
            reasons.append("EVIDENCE_INTEGRITY_FAILURE")
        return {
            "attempt_id": attempt_id,
            "job_id": attempt["job_id"],
            "job_status": job["status"],
            "attempt_state": attempt["state"],
            "expired_lease": expired,
            "reasons": reasons,
            "requires_review": bool(reasons),
            "retry_authorized": False,
            "safe_to_resubmit": False,
        }

    def audit_review(self, attempt_id):
        report = self.inspect(attempt_id)
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO attempt_recovery_audit(attempt_id,action,detail,recorded_at) VALUES (?,?,?,?)",
                (
                    attempt_id,
                    "REVIEW_REQUIRED",
                    json.dumps(report, sort_keys=True),
                    datetime.now(UTC).isoformat(),
                ),
            )
        return report

    def history(self, attempt_id):
        with self.repo.connection() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM attempt_recovery_audit WHERE attempt_id=? ORDER BY id",
                    (attempt_id,),
                )
            ]
