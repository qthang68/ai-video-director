"""Mock status adapter. Observations are untrusted until authenticated verification."""

from datetime import UTC, datetime

from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_job_repository import JobRepositoryError
from orchestration.render_provider_reconciliation import ProviderReconciliation


class MockStatusAdapter:
    def __init__(self, statuses=None):
        self.statuses = dict(statuses or {})

    def get_status(self, remote_id):
        return self.statuses.get(remote_id, "UNKNOWN")


class ProviderStatusService:
    def __init__(self, repo, adapter):
        if not isinstance(adapter, MockStatusAdapter):
            raise JobRepositoryError("Only mock adapter allowed")
        self.attempts = RenderAttemptRepository(repo)
        self.evidence = ProviderReconciliation(repo)
        self.adapter = adapter

    def observe(self, attempt_id):
        attempt = self.attempts.get(attempt_id)
        if not attempt or not attempt["provider_job_id"]:
            raise JobRepositoryError("Bound attempt required")
        state = self.adapter.get_status(attempt["provider_job_id"])
        if state not in (
            "RUNNING",
            "SUCCEEDED",
            "FAILED",
            "CANCELLED",
            "NOT_FOUND",
            "UNKNOWN",
        ):
            raise JobRepositoryError("Invalid mock status")
        recorded = self.evidence.record(
            attempt["job_id"],
            provider=attempt["provider"],
            provider_job_id=attempt["provider_job_id"],
            observed_status=state,
            evidence={
                "attempt_id": attempt_id,
                "adapter": "mock",
                "authenticated": False,
            },
            observed_at=datetime.now(UTC).isoformat(),
        )
        return {
            "attempt_id": attempt_id,
            "status": state,
            "evidence_id": recorded["evidence_id"],
            "retry_authorized": False,
        }
