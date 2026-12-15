"""C3 synchronous mock worker. No real provider calls or MP4 production.
Requires an existing paid-confirmed Cost Guard reservation before claim.
Mock bytes are not accepted as a validated MP4 or marked COMPLETED.
"""

from orchestration.render_atomic_claim import AtomicReservedClaim
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_provider import MockRenderProvider
from orchestration.render_worker_lease import WorkerLeaseManager


class RenderWorker:
    def __init__(self, repo: RenderJobRepository, provider: MockRenderProvider):
        if not isinstance(provider, MockRenderProvider):
            raise JobRepositoryError("C3 only accepts MockRenderProvider")
        self.repo = repo
        self.provider = provider
        self.leases = WorkerLeaseManager(repo)
        self.cost = RenderCostGuard(repo)
        self.atomic_claim = AtomicReservedClaim(repo)

    def run_once(self, worker_id: str, project_id: str | None = None):
        # Atomic reservation-qualified selection, lease, state and event.
        claim = self.atomic_claim.claim_next(worker_id, project_id=project_id)
        if claim is None:
            return None
        job_id = claim["job_id"]
        try:
            self.provider.render({"job_id": job_id})
            # Mock output is not MP4. Stop before DOWNLOADING/VALIDATING/COMPLETED.
            return {
                "job_id": job_id,
                "status": "SUBMITTING",
                "needs_reconciliation": True,
                "reason": "Mock render completed; no validated MP4",
            }
        except Exception as exc:
            return {
                "job_id": job_id,
                "status": "SUBMITTING",
                "needs_reconciliation": True,
                "reason": str(exc),
            }
        finally:
            self.leases.release(job_id, claim["lease_token"])
