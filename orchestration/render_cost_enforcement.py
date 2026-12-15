"""Fail-closed entry point for settlement/release. Never mutates reservations."""

from orchestration.render_billing_evidence import BillingEvidence
from orchestration.render_cost_authorization import CostAuthorization
from orchestration.render_job_repository import JobRepositoryError


class CostEnforcement:
    def __init__(self, repo):
        self.repo = repo
        self.authorization = CostAuthorization(repo)
        self.billing = BillingEvidence(repo)

    def settle(self, job_id, attempt_id, actual_cost):
        self.authorization.evaluate(
            job_id, "SETTLE", attempt_id=attempt_id, actual_cost=actual_cost
        )
        raise JobRepositoryError(
            "Settlement blocked: verified billing authorization unavailable"
        )

    def release(self, job_id, attempt_id):
        self.authorization.evaluate(job_id, "RELEASE", attempt_id=attempt_id)
        raise JobRepositoryError(
            "Release blocked: verified provider outcome unavailable"
        )
