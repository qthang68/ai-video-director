"""Fail-closed provider billing evidence verification, offline only."""

import hashlib
import json
from datetime import UTC, datetime

from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_billing_evidence import BillingEvidence
from orchestration.render_cost_guard import money
from orchestration.render_evidence_freshness import check_freshness
from orchestration.render_job_repository import JobRepositoryError


class BillingVerifier:
    def __init__(self, repo):
        self.repo = repo
        RenderAttemptRepository(repo)
        BillingEvidence(repo)
        with repo.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS billing_verification_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT, evidence_id INTEGER NOT NULL,
                attempt_id TEXT NOT NULL, accepted INTEGER NOT NULL CHECK(accepted=0),
                reason TEXT NOT NULL, checked_at TEXT NOT NULL)""")

    def verify(self, evidence_id, attempt_id, *, max_age_seconds=300):
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            evidence = db.execute(
                "SELECT * FROM billing_evidence_v3 WHERE id=?", (evidence_id,)
            ).fetchone()
            attempt = db.execute(
                "SELECT * FROM render_attempts_v3 WHERE attempt_id=?", (attempt_id,)
            ).fetchone()
            reasons = []
            if not attempt or not attempt["provider_job_id"]:
                reasons.append("missing bound attempt")
            if not evidence or evidence["attempt_id"] != attempt_id:
                reasons.append("evidence attempt mismatch")
            if evidence:
                try:
                    payload = json.loads(evidence["payload_json"])
                    material = json.dumps(
                        [
                            evidence["attempt_id"],
                            evidence["amount"],
                            evidence["source"],
                            evidence["observed_at"],
                            evidence["payload_json"],
                        ]
                    )
                    digest = hashlib.sha256(material.encode()).hexdigest()
                    if digest != evidence["sha256"]:
                        reasons.append("hash mismatch")
                    if not isinstance(payload, dict):
                        reasons.append("invalid payload")
                    money(evidence["amount"])
                except (ValueError, TypeError, JobRepositoryError):
                    reasons.append("malformed evidence")
                if not check_freshness(
                    evidence["observed_at"], max_age_seconds=max_age_seconds
                ):
                    reasons.append("stale or invalid timestamp")
                if evidence["source"] == "mock" or evidence["authenticated"] != 1:
                    reasons.append("untrusted provider source")
            reasons.append("authenticated provider billing adapter unavailable")
            reason = "; ".join(reasons)
            db.execute(
                "INSERT INTO billing_verification_audit(evidence_id,attempt_id,accepted,reason,checked_at) VALUES (?,?,0,?,?)",
                (evidence_id, attempt_id, reason, datetime.now(UTC).isoformat()),
            )
            return {"verified": False, "settlement_authorized": False, "reason": reason}
