"""C2.1 tests: SQLite isolated in tmp_path; no worker/provider calls."""

import pytest

from orchestration.render_job_queue import RenderJobQueue
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository


@pytest.fixture
def queue(tmp_path):
    return RenderJobQueue(RenderJobRepository(tmp_path / "jobs.sqlite3"))


def job(queue, scene, project="p1", priority=100):
    return queue.repository.create_job(
        project_id=project,
        scene_id=scene,
        provider="mock",
        model="test",
        request={"scene": scene},
        priority=priority,
    )


def test_enqueue_pending(queue):
    item = job(queue, "s1")
    assert queue.enqueue(item["job_id"])["status"] == "QUEUED"


def test_enqueue_idempotent(queue):
    item = job(queue, "s1")
    queue.enqueue(item["job_id"])
    queue.enqueue(item["job_id"])
    assert len(queue.repository.events(item["job_id"])) == 2


def test_cannot_enqueue_inflight(queue):
    item = job(queue, "s1")
    queue.enqueue(item["job_id"])
    queue.repository.transition(item["job_id"], "SUBMITTING")
    with pytest.raises(JobRepositoryError, match="Cannot enqueue"):
        queue.enqueue(item["job_id"])


def test_priority_order(queue):
    low = job(queue, "low", priority=200)
    high = job(queue, "high", priority=10)
    queue.enqueue(low["job_id"])
    queue.enqueue(high["job_id"])
    assert [x["job_id"] for x in queue.list_ready()] == [high["job_id"], low["job_id"]]


def test_fifo_for_same_priority(queue):
    first = job(queue, "first")
    second = job(queue, "second")
    queue.enqueue(first["job_id"])
    queue.enqueue(second["job_id"])
    assert [x["job_id"] for x in queue.list_ready()] == [
        first["job_id"],
        second["job_id"],
    ]


def test_enqueue_project_only_pending(queue):
    first = job(queue, "first")
    second = job(queue, "second")
    queue.enqueue(first["job_id"])
    result = queue.enqueue_project("p1")
    assert [x["job_id"] for x in result] == [second["job_id"]]
    assert queue.statistics("p1")["QUEUED"] == 2


def test_project_isolation(queue):
    a = job(queue, "a", project="p1")
    b = job(queue, "b", project="p2")
    queue.enqueue_project("p1")
    assert [x["job_id"] for x in queue.list_ready("p1")] == [a["job_id"]]
    assert queue.repository.get_job(b["job_id"])["status"] == "PENDING"


def test_statistics(queue):
    a = job(queue, "a")
    job(queue, "b")
    queue.enqueue(a["job_id"])
    assert queue.statistics("p1")["TOTAL"] == 2
    assert queue.statistics("p1")["PENDING"] == 1
    assert queue.statistics("p1")["QUEUED"] == 1


def test_list_limit(queue):
    for i in range(3):
        item = job(queue, f"s{i}")
        queue.enqueue(item["job_id"])
    assert len(queue.list_ready(limit=2)) == 2


def test_invalid_limit(queue):
    with pytest.raises(JobRepositoryError):
        queue.list_ready(limit=0)


def test_unknown_job_rejected(queue):
    with pytest.raises(JobRepositoryError, match="not found"):
        queue.enqueue("missing")


def test_queue_snapshot_does_not_claim(queue):
    item = job(queue, "s1")
    queue.enqueue(item["job_id"])
    queue.list_ready()
    assert queue.repository.get_job(item["job_id"])["status"] == "QUEUED"
