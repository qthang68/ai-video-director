import pytest
from orchestration.render_provider_reconciliation import ProviderReconciliation

from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    job = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )
    return repo, ProviderReconciliation(repo), job["job_id"]


def observe(env, status="UNKNOWN"):
    return env[1].record(
        env[2],
        provider="mock",
        provider_job_id="remote1",
        observed_status=status,
        evidence={"source": "mock status snapshot"},
    )


def test_records_evidence(env):
    assert observe(env)["observed_status"] == "UNKNOWN"
    assert len(env[1].history(env[2])) == 1


def test_chain_two_records(env):
    observe(env, "RUNNING")
    observe(env, "SUCCEEDED")
    assert env[1].verify_chain(env[2])


def test_tamper_detected(env):
    observe(env)
    with env[0].connection() as db:
        db.execute(
            "UPDATE provider_reconciliation_evidence SET observed_status='FAILED'"
        )
    assert not env[1].verify_chain(env[2])


def test_provider_mismatch_rejected(env):
    with pytest.raises(JobRepositoryError):
        env[1].record(
            env[2],
            provider="other",
            provider_job_id="remote1",
            observed_status="UNKNOWN",
            evidence={},
        )


def test_unknown_never_authorizes_retry(env):
    assert observe(env)["retry_authorized"] is False


def test_not_found_never_authorizes_retry(env):
    assert observe(env, "NOT_FOUND")["retry_authorized"] is False


def test_reopen_persists(env):
    observe(env)
    assert (
        len(
            ProviderReconciliation(RenderJobRepository(env[0].database)).history(env[2])
        )
        == 1
    )


def test_invalid_observation_rejected(env):
    with pytest.raises(JobRepositoryError):
        env[1].record(
            env[2],
            provider="mock",
            provider_job_id="remote1",
            observed_status="INVALID",
            evidence={},
        )
