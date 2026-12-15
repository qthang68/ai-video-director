from datetime import UTC, datetime, timedelta

import pytest

from orchestration.render_attempt_lifecycle import AttemptLifecycle
from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_evidence_freshness import check_freshness
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_provider_status import (
    MockStatusAdapter,
    ProviderStatusService,
)


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    job = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    attempts = RenderAttemptRepository(repo)
    aid = attempts.create(job)
    return repo, attempts, aid, AttemptLifecycle(repo)


def test_transition_to_unknown(env):
    env[3].transition(env[2], "UNKNOWN")
    assert env[1].get(env[2])["state"] == "UNKNOWN"


def test_terminal_transition_blocked(env):
    env[3].transition(env[2], "UNKNOWN")
    env[3].transition(env[2], "FAILED")
    with pytest.raises(JobRepositoryError):
        env[3].transition(env[2], "SUBMITTED")


def test_unresolved_attempt_blocks_retry(env):
    assert env[3].inspect_evidence(env[2])["unresolved"]
    assert not env[3].inspect_evidence(env[2])["retry_authorized"]


def test_mock_evidence_fresh_but_not_authorized(env):
    env[1].bind_remote(env[2], "remote1")
    ProviderStatusService(env[0], MockStatusAdapter({"remote1": "RUNNING"})).observe(
        env[2]
    )
    result = env[3].inspect_evidence(env[2])
    assert result["fresh"] and not result["retry_authorized"]


def test_stale_evidence_rejected():
    old = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert not check_freshness(old, max_age_seconds=300)


def test_future_evidence_rejected():
    future = (datetime.now(UTC) + timedelta(minutes=2)).isoformat()
    assert not check_freshness(future)


def test_naive_timestamp_rejected():
    assert not check_freshness("2026-12-15T12:00:00")


def test_no_evidence_is_not_fresh(env):
    assert not env[3].inspect_evidence(env[2])["fresh"]
