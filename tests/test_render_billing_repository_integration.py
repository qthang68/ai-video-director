import pytest

from orchestration.render_attempt_repository import (
    RenderAttemptRepository,
)
from orchestration.render_billing_adapter_mock import (
    MockBillingAdapter,
)
from orchestration.render_billing_repository_gate import (
    BillingRepositoryGate,
)
from orchestration.render_billing_repository_integration import (
    BillingRepositoryIntegration,
)
from orchestration.render_job_repository import (
    JobRepositoryError,
    RenderJobRepository,
)


@pytest.fixture
def env(tmp_path):

    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")

    job = repo.create_job(
        project_id="p",
        scene_id="s",
        provider="mock",
        model="test",
        request={},
    )

    job_id = job["job_id"]

    attempts = RenderAttemptRepository(repo)

    attempt_id = attempts.create(job_id)

    attempts.bind_remote(
        attempt_id,
        "mock-remote-1",
    )

    adapter = MockBillingAdapter(amount="0.50")

    integration = BillingRepositoryIntegration(
        repo,
        adapter,
    )

    return (
        repo,
        job_id,
        attempt_id,
        adapter,
        integration,
    )


def test_repository_observation_persisted(env):

    result = env[4].observe(env[2])

    assert result["evidence_id"] > 0

    assert result["trusted"] is False


def test_observation_idempotent(env):

    first = env[4].observe(env[2])

    second = env[4].observe(env[2])

    assert first["evidence_id"] == second["evidence_id"]

    assert second["idempotent"] is True


def test_provider_identity_preserved(env):

    env[4].observe(env[2])

    history = env[4].history(env[1])

    assert history[0]["provider"] == "mock"

    assert history[0]["provider_job_id"] == "mock-remote-1"


def test_unknown_attempt_rejected(env):

    with pytest.raises(JobRepositoryError):
        env[4].observe("unknown-attempt")


def test_unbound_attempt_rejected(env):

    repo = env[0]

    job = repo.create_job(
        project_id="p",
        scene_id="another",
        provider="mock",
        model="test",
        request={},
    )

    attempt_id = RenderAttemptRepository(repo).create(job["job_id"])

    with pytest.raises(JobRepositoryError):
        env[4].observe(attempt_id)


def test_mock_evidence_never_authorizes(env):

    gate = BillingRepositoryGate(
        env[0],
        env[3],
    )

    result = gate.observe_and_evaluate(env[2])

    assert result["trusted"] is False

    assert result["settlement_authorized"] is False


def test_receipt_not_consumed(env):

    gate = BillingRepositoryGate(
        env[0],
        env[3],
    )

    gate.observe_and_evaluate(env[2])

    with env[0].connection() as db:
        count = db.execute(
            """
            SELECT COUNT(*)
            FROM billing_receipt_consumption
            """
        ).fetchone()[0]

    assert count == 0


def test_reopen_preserves_observation(env):

    env[4].observe(env[2])

    reopened = RenderJobRepository(env[0].database)

    integration = BillingRepositoryIntegration(
        reopened,
        MockBillingAdapter(),
    )

    history = integration.history(env[1])

    assert len(history) == 1

    assert history[0]["attempt_id"] == env[2]
