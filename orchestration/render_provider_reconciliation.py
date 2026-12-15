"""V3 provider reconciliation evidence ledger. No remote calls or automatic retry.
Evidence is an observation, not proof that a request was never accepted.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository

STATES = {"RUNNING", "SUCCEEDED", "FAILED", "CANCELLED", "NOT_FOUND", "UNKNOWN"}


class ProviderReconciliation:
    def __init__(self, repo: RenderJobRepository):
        self.repo = repo
        with repo.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS provider_reconciliation_evidence (
                evidence_id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL REFERENCES render_jobs(job_id),
                provider TEXT NOT NULL, provider_job_id TEXT,
                observed_status TEXT NOT NULL, observed_at TEXT NOT NULL,
                evidence_json TEXT NOT NULL, evidence_sha256 TEXT NOT NULL,
                previous_sha256 TEXT,
                recorded_at TEXT NOT NULL)""")
            db.execute(
                "CREATE INDEX IF NOT EXISTS ix_provider_evidence_job ON provider_reconciliation_evidence(job_id,evidence_id)"
            )

    def record(
        self,
        job_id: str,
        *,
        provider: str,
        provider_job_id: str | None,
        observed_status: str,
        evidence: dict,
        observed_at: str | None = None,
    ) -> dict:
        if observed_status not in STATES or not isinstance(evidence, dict):
            raise JobRepositoryError("Invalid provider observation")
        if not isinstance(provider, str) or not provider.strip():
            raise JobRepositoryError("Provider required")
        if provider_job_id is not None and (
            not isinstance(provider_job_id, str) or not provider_job_id.strip()
        ):
            raise JobRepositoryError("Invalid provider job ID")
        timestamp = observed_at or datetime.now(UTC).isoformat()
        try:
            parsed = datetime.fromisoformat(timestamp)
            if parsed.tzinfo is None:
                raise ValueError("Timezone required")
            payload = json.dumps(
                evidence, sort_keys=True, ensure_ascii=False, allow_nan=False
            )
        except (ValueError, TypeError) as exc:
            raise JobRepositoryError("Invalid timestamp or evidence") from exc
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute(
                "SELECT provider,provider_job_id FROM render_jobs WHERE job_id=?",
                (job_id,),
            ).fetchone()
            if job is None or job["provider"] != provider:
                raise JobRepositoryError("Job/provider mismatch")
            if job["provider_job_id"] and job["provider_job_id"] != provider_job_id:
                raise JobRepositoryError("Provider job ID mismatch")
            prior = db.execute(
                "SELECT evidence_sha256 FROM provider_reconciliation_evidence WHERE job_id=? ORDER BY evidence_id DESC LIMIT 1",
                (job_id,),
            ).fetchone()
            previous = prior["evidence_sha256"] if prior else None
            record = {
                "job_id": job_id,
                "provider": provider,
                "provider_job_id": provider_job_id,
                "observed_status": observed_status,
                "observed_at": timestamp,
                "evidence": evidence,
                "previous_sha256": previous,
            }
            digest = hashlib.sha256(
                json.dumps(
                    record, sort_keys=True, ensure_ascii=False, allow_nan=False
                ).encode("utf-8")
            ).hexdigest()
            cursor = db.execute(
                """INSERT INTO provider_reconciliation_evidence
                (job_id,provider,provider_job_id,observed_status,observed_at,evidence_json,evidence_sha256,previous_sha256,recorded_at)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    job_id,
                    provider,
                    provider_job_id,
                    observed_status,
                    timestamp,
                    payload,
                    digest,
                    previous,
                    datetime.now(UTC).isoformat(),
                ),
            )
            return {
                "evidence_id": cursor.lastrowid,
                "sha256": digest,
                "observed_status": observed_status,
                "retry_authorized": False,
            }

    def history(self, job_id: str) -> list[dict]:
        with self.repo.connection() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM provider_reconciliation_evidence WHERE job_id=? ORDER BY evidence_id",
                    (job_id,),
                )
            ]

    def verify_chain(self, job_id: str) -> bool:
        previous = None
        for row in self.history(job_id):
            if row["previous_sha256"] != previous:
                return False
            record = {
                "job_id": row["job_id"],
                "provider": row["provider"],
                "provider_job_id": row["provider_job_id"],
                "observed_status": row["observed_status"],
                "observed_at": row["observed_at"],
                "evidence": json.loads(row["evidence_json"]),
                "previous_sha256": previous,
            }
            digest = hashlib.sha256(
                json.dumps(
                    record, sort_keys=True, ensure_ascii=False, allow_nan=False
                ).encode("utf-8")
            ).hexdigest()
            if digest != row["evidence_sha256"]:
                return False
            previous = digest
        return True
