"""C3 synchronous mock worker. No real provider calls or MP4 production.
Requires an existing paid-confirmed Cost Guard reservation before claim.
Mock bytes are not accepted as a validated MP4 or marked COMPLETED.
"""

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

    def run_once(self, worker_id: str, project_id: str | None = None):
        # Require reservation BEFORE claiming and submitting. Selection and
        # claim are in one transaction to prevent a race with other workers.
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            sql = """SELECT j.job_id FROM render_jobs j
                JOIN cost_reservations c ON c.job_id=j.job_id
                WHERE j.status='QUEUED' AND c.state='RESERVED'"""
            args = []
            if project_id is not None:
                sql += " AND j.project_id=?"
                args.append(project_id)
            sql += " ORDER BY j.priority,j.created_at,j.job_id LIMIT 1"
            row = db.execute(sql, args).fetchone()
        if row is None:
            return None
        # Claim may select a different QUEUED job without a reservation.
        # To fail closed, require the next claim to match the prechecked job.
        # C3 does not submit if the claim differs.
        claim = self.leases.claim_next(worker_id, project_id=project_id)
        if claim is None:
            return None
        job_id = claim["job_id"]
        if job_id != row["job_id"]:
            return {
                "job_id": job_id,
                "status": "SUBMITTING",
                "needs_reconciliation": True,
                "reason": "Claim did not match reserved job; no provider call",
            }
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
