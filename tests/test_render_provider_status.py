import pytest

from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_provider_status import (
    MockStatusAdapter,
    ProviderStatusService,
)


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    j = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    return repo, j, RenderAttemptRepository(repo)


def test_unique_attempt_id(env):
    assert env[2].get(env[2].create(env[1]))["job_id"] == env[1]


def test_no_second_active_attempt(env):
    env[2].create(env[1])
    with pytest.raises(JobRepositoryError):
        env[2].create(env[1])


def test_remote_binding(env):
    a = env[2].create(env[1])
    env[2].bind_remote(a, "remote1")
    assert env[2].get(a)["provider_job_id"] == "remote1"


def test_mock_status_evidence(env):
    a = env[2].create(env[1])
    env[2].bind_remote(a, "remote1")
    result = ProviderStatusService(
        env[0], MockStatusAdapter({"remote1": "RUNNING"})
    ).observe(a)
    assert result["status"] == "RUNNING" and not result["retry_authorized"]


def test_unknown_never_authorizes(env):
    a = env[2].create(env[1])
    env[2].bind_remote(a, "remote1")
    assert not ProviderStatusService(env[0], MockStatusAdapter()).observe(a)[
        "retry_authorized"
    ]


def test_unbound_rejected(env):
    a = env[2].create(env[1])
    with pytest.raises(JobRepositoryError):
        ProviderStatusService(env[0], MockStatusAdapter()).observe(a)


def test_reopen_persists_attempt(env):
    a = env[2].create(env[1])
    assert RenderAttemptRepository(RenderJobRepository(env[0].database)).get(a)


def test_invalid_remote_rejected(env):
    a = env[2].create(env[1])
    with pytest.raises(JobRepositoryError):
        env[2].bind_remote(a, "")
