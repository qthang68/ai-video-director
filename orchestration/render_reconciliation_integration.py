"""Fail-closed bridge between reconciliation evidence, recovery and retry.
No automatic provider calls, lease deletion, or retry authorization.
"""

from __future__ import annotations

from orchestration.render_checkpoint import RenderCheckpoint
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_provider_reconciliation import ProviderReconciliation
from orchestration.render_retry_manager import RetryManager


class ReconciliationIntegration:
    def __init__(self, repository: RenderJobRepository):
        self.repo = repository
        self.evidence = ProviderReconciliation(repository)
        self.recovery = RenderCheckpoint(repository)
        self.retry = RetryManager(repository)

    def inspect_job(self, job_id: str) -> dict:
        job = self.repo.get_job(job_id)
        if job is None:
            raise JobRepositoryError("Job not found")
        history = self.evidence.history(job_id)
        chain_valid = self.evidence.verify_chain(job_id)
        expired = any(
            r["job_id"] == job_id for r in self.recovery.inspect(job["project_id"])
        )
        return {
            "job_id": job_id,
            "status": job["status"],
            "expired_lease": expired,
            "evidence_count": len(history),
            "evidence_chain_valid": chain_valid,
            "latest_observation": history[-1]["observed_status"] if history else None,
            "retry_authorized": False,
            "requires_manual_reconciliation": expired or not chain_valid,
        }

    def record_observation(
        self,
        job_id: str,
        *,
        provider: str,
        provider_job_id: str | None,
        observed_status: str,
        evidence: dict,
    ) -> dict:
        return self.evidence.record(
            job_id,
            provider=provider,
            provider_job_id=provider_job_id,
            observed_status=observed_status,
            evidence=evidence,
        )

    def flag_expired(self, job_id: str) -> bool:
        return self.recovery.record_review_required(job_id)

    def request_retry(self, job_id: str, error_code: str) -> None:
        """Intentionally fail closed until a verified provider adapter exists."""
        raise JobRepositoryError(
            "Retry blocked: authenticated provider reconciliation and cost approval not implemented"
        )
