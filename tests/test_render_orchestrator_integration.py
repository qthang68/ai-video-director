"""V3 integration safety tests. All SQLite and media are temporary; no paid API.
Run: python -m pytest tests/test_render_orchestrator_integration.py -v -rs
"""

import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from orchestration.render_atomic_claim import AtomicReservedClaim
from orchestration.render_checkpoint import RenderCheckpoint
from orchestration.render_completion import RenderCompletion
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_queue import RenderJobQueue
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_provider import MockRenderProvider
from orchestration.render_retry_manager import RetryManager
from orchestration.render_worker import RenderWorker
from orchestration.render_worker_lease import WorkerLeaseManager
from streamlit_render_dashboard_v3 import read_dashboard


@pytest.fixture
def system(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    cost = RenderCostGuard(repo)
    for project in ("p1", "p2"):
        cost.set_limits(
            project, project_budget="10.00", daily_budget="10.00", per_job_budget="2.00"
        )
    return (
        repo,
        RenderJobQueue(repo),
        cost,
        AtomicReservedClaim(repo),
        WorkerLeaseManager(repo),
    )


def add(system, scene="scene_001", project="p1", reserved=False):
    repo, queue, cost, _, _ = system
    j = repo.create_job(
        project_id=project,
        scene_id=scene,
        provider="mock",
        model="test",
        request={"scene": scene},
    )
    queue.enqueue(j["job_id"])
    if reserved:
        cost.reserve(j["job_id"], "1.00", confirmed=True)
    return j["job_id"]


def test_reservation_and_claim(system):
    j = add(system, reserved=True)
    assert system[3].claim_next("worker")["job_id"] == j
    assert system[0].get_job(j)["status"] == "SUBMITTING"


def test_unreserved_job_is_skipped(system):
    a = add(system, "a")
    b = add(system, "b", reserved=True)
    assert system[3].claim_next("worker")["job_id"] == b
    assert system[0].get_job(a)["status"] == "QUEUED"


def test_two_workers_never_claim_same_job(system):
    add(system, reserved=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda n: system[3].claim_next(f"w{n}"), range(2)))
    assert sum(x is not None for x in results) == 1


def test_mock_worker_not_completed(system):
    j = add(system, reserved=True)
    provider = MockRenderProvider()
    RenderWorker(system[0], provider).run_once("w")
    assert provider.calls == 1 and system[0].get_job(j)["status"] != "COMPLETED"


def test_expired_lease_requires_reconciliation(system):
    j = add(system, reserved=True)
    claim = system[3].claim_next("w")
    with system[0].connection() as db:
        db.execute(
            "UPDATE render_job_leases SET expires_at=? WHERE job_id=?",
            ((datetime.now(UTC) - timedelta(seconds=1)).isoformat(), j),
        )
    assert RenderCheckpoint(system[0]).inspect()[0]["safe_to_resubmit"] is False
    assert system[0].get_job(j)["status"] == "SUBMITTING"


def test_retry_reconciliation_gate(system):
    j = add(system, reserved=True)
    claim = system[3].claim_next("w")
    system[4].release(j, claim["lease_token"])
    with pytest.raises(JobRepositoryError, match="reconciliation"):
        RetryManager(system[0]).schedule(j, "HTTP_503")


def test_project_isolation(system):
    a = add(system, "a", "p1", True)
    b = add(system, "b", "p2", True)
    assert system[3].claim_next("w", project_id="p2")["job_id"] == b
    assert system[0].get_job(a)["status"] == "QUEUED"


def test_dashboard_is_read_only(system):
    add(system, reserved=True)
    before = system[0].database.read_bytes()
    assert read_dashboard(system[0].database, "p1")["available"]
    assert system[0].database.read_bytes() == before


def test_invalid_mp4_never_completes(system, tmp_path):
    j = add(system, reserved=True)
    claim = system[3].claim_next("w")
    for status in ("RUNNING", "DOWNLOADING", "VALIDATING"):
        system[0].transition(j, status)
    bad = tmp_path / "invalid.mp4"
    bad.write_bytes(b"invalid")
    with pytest.raises(JobRepositoryError, match="validation failed"):
        RenderCompletion(system[0]).complete(j, claim["lease_token"], bad)
    assert system[0].get_job(j)["status"] == "VALIDATING"


def test_valid_mp4_fenced_completion(system, tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg and FFprobe required")
    j = add(system, reserved=True)
    claim = system[3].claim_next("w")
    for status in ("RUNNING", "DOWNLOADING", "VALIDATING"):
        system[0].transition(j, status)
    media = tmp_path / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=160x120:r=10:d=1",
            "-c:v",
            "mpeg4",
            str(media),
        ],
        check=True,
        timeout=30,
    )
    with pytest.raises(JobRepositoryError, match="lease"):
        RenderCompletion(system[0]).complete(j, "invalid-token", media)
    assert (
        RenderCompletion(system[0]).complete(j, claim["lease_token"], media)["status"]
        == "COMPLETED"
    )
