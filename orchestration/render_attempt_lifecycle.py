"""Attempt lifecycle and evidence consistency. No network or automatic retry."""

from datetime import UTC, datetime

from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_evidence_freshness import check_freshness
from orchestration.render_job_repository import JobRepositoryError
from orchestration.render_provider_reconciliation import ProviderReconciliation

ALLOWED = {
    "CREATED": {"SUBMITTED", "UNKNOWN"},
    "SUBMITTED": {"UNKNOWN", "SUCCEEDED", "FAILED", "CANCELLED"},
    "UNKNOWN": {"SUCCEEDED", "FAILED", "CANCELLED"},
    "SUCCEEDED": set(),
    "FAILED": set(),
    "CANCELLED": set(),
}


class AttemptLifecycle:
    def __init__(self, repo):
        self.repo = repo
        self.attempts = RenderAttemptRepository(repo)
        self.evidence = ProviderReconciliation(repo)
        with repo.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS attempt_lifecycle_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                attempt_id TEXT NOT NULL REFERENCES render_attempts_v3(attempt_id),
                old_state TEXT NOT NULL,new_state TEXT NOT NULL,
                recorded_at TEXT NOT NULL)""")

    def transition(self, attempt_id, new_state):
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT state FROM render_attempts_v3 WHERE attempt_id=?", (attempt_id,)
            ).fetchone()
            if not row or new_state not in ALLOWED.get(row["state"], set()):
                raise JobRepositoryError("Illegal attempt transition")
            stamp = datetime.now(UTC).isoformat()
            db.execute(
                "UPDATE render_attempts_v3 SET state=?,updated_at=? WHERE attempt_id=?",
                (new_state, stamp, attempt_id),
            )
            db.execute(
                "INSERT INTO attempt_lifecycle_events(attempt_id,old_state,new_state,recorded_at) VALUES (?,?,?,?)",
                (attempt_id, row["state"], new_state, stamp),
            )

    def inspect_evidence(self, attempt_id, max_age_seconds=300):
        attempt = self.attempts.get(attempt_id)
        if not attempt:
            raise JobRepositoryError("Unknown attempt")
        history = self.evidence.history(attempt["job_id"])
        matching = []
        import json

        for row in history:
            try:
                payload = json.loads(row["evidence_json"])
            except (TypeError, ValueError):
                continue
            if (
                payload.get("attempt_id") == attempt_id
                and row["provider_job_id"] == attempt["provider_job_id"]
                and row["provider"] == attempt["provider"]
            ):
                matching.append(row)
        latest = matching[-1] if matching else None
        valid_chain = self.evidence.verify_chain(attempt["job_id"])
        fresh = bool(
            latest
            and check_freshness(latest["observed_at"], max_age_seconds=max_age_seconds)
        )
        unresolved = attempt["state"] in ("CREATED", "SUBMITTED", "UNKNOWN")
        return {
            "attempt_id": attempt_id,
            "evidence_found": bool(latest),
            "chain_valid": valid_chain,
            "fresh": fresh,
            "unresolved": unresolved,
            "retry_authorized": False,
        }
