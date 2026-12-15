"""C1 SQLite repository regression tests. Database is always in tmp_path."""

import pytest
from orchestration.render_job_repository import (
    JobRepositoryError,
    RenderJobRepository,
    fingerprint,
)


@pytest.fixture
def repo(tmp_path):
    return RenderJobRepository(tmp_path / "jobs.sqlite3")


def create(repo, project="project_a", scene="scene_001", request=None):
    return repo.create_job(
        project_id=project,
        scene_id=scene,
        provider="mock",
        model="test",
        request=request or {"prompt": "city"},
    )


def test_create_and_read(repo):
    job = create(repo)
    assert repo.get_job(job["job_id"])["status"] == "PENDING"


def test_deduplication(repo):
    assert create(repo)["job_id"] == create(repo)["job_id"]
    assert len(repo.list_jobs("project_a")) == 1


def test_different_scenes_not_deduplicated(repo):
    assert create(repo)["job_id"] != create(repo, scene="scene_002")["job_id"]


def test_project_isolation(repo):
    create(repo)
    create(repo, project="project_b")
    assert len(repo.list_jobs("project_a")) == 1
    assert len(repo.list_jobs("project_b")) == 1


def test_valid_transition_and_history(repo):
    job = create(repo)
    updated = repo.transition(job["job_id"], "QUEUED", expected_status="PENDING")
    assert updated["status"] == "QUEUED"
    assert [e["new_status"] for e in repo.events(job["job_id"])] == [
        "PENDING",
        "QUEUED",
    ]


def test_illegal_transition_rolled_back(repo):
    job = create(repo)
    with pytest.raises(JobRepositoryError, match="Illegal"):
        repo.transition(job["job_id"], "COMPLETED")
    assert repo.get_job(job["job_id"])["status"] == "PENDING"
    assert len(repo.events(job["job_id"])) == 1


def test_stale_state_rejected(repo):
    job = create(repo)
    repo.transition(job["job_id"], "QUEUED")
    with pytest.raises(JobRepositoryError, match="State conflict"):
        repo.transition(job["job_id"], "CANCELLED", expected_status="PENDING")


def test_completed_is_terminal(repo):
    job = create(repo)
    for status in (
        "QUEUED",
        "SUBMITTING",
        "RUNNING",
        "DOWNLOADING",
        "VALIDATING",
        "COMPLETED",
    ):
        repo.transition(job["job_id"], status)
    with pytest.raises(JobRepositoryError):
        repo.transition(job["job_id"], "QUEUED")


def test_persistence_after_reopen(repo):
    job = create(repo)
    reopened = RenderJobRepository(repo.database)
    assert reopened.get_job(job["job_id"])["job_id"] == job["job_id"]


def test_invalid_input_rejected(repo):
    with pytest.raises(JobRepositoryError):
        create(repo, project="")
    with pytest.raises(JobRepositoryError):
        repo.create_job(
            project_id="p",
            scene_id="s",
            provider="mock",
            model="test",
            request={},
            max_attempts=0,
        )


def test_fingerprint_order_independent():
    assert fingerprint({"a": 1, "b": 2}) == fingerprint({"b": 2, "a": 1})


def test_list_by_status(repo):
    a = create(repo)
    create(repo, scene="scene_002")
    repo.transition(a["job_id"], "QUEUED")
    assert len(repo.list_jobs("project_a", "QUEUED")) == 1
    assert len(repo.list_jobs("project_a", "PENDING")) == 1
