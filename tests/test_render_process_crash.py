"""Real subprocess termination test, Windows/Linux, isolated SQLite only."""

import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from orchestration.render_job_repository import RenderJobRepository
from orchestration.render_worker_fencing import WorkerFencing


def test_terminate_after_claim_preserves_job_and_blocks_reclaim(tmp_path):
    database = tmp_path / "crash.sqlite3"
    ready = tmp_path / "claimed.ready"
    repo = RenderJobRepository(database)
    job = repo.create_job(
        project_id="crash_project",
        scene_id="scene_001",
        provider="mock",
        model="test",
        request={"prompt": "test"},
    )
    repo.transition(job["job_id"], "QUEUED")
    script = """import sys,time
from pathlib import Path
from orchestration.render_job_repository import RenderJobRepository
from orchestration.render_worker_lease import WorkerLeaseManager
repo=RenderJobRepository(sys.argv[1])
claim=WorkerLeaseManager(repo).claim_next('crash-worker', project_id='crash_project')
if not claim: sys.exit(2)
Path(sys.argv[2]).write_text(claim['job_id'],encoding='utf-8')
while True: time.sleep(1)
"""
    root = str(Path(__file__).resolve().parents[1])
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [root, env.get("PYTHONPATH")]))
    proc = subprocess.Popen(
        [sys.executable, "-c", script, str(database), str(ready)],
        cwd=root,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 15
        while (
            not ready.exists() and proc.poll() is None and time.monotonic() < deadline
        ):
            time.sleep(0.05)
        assert ready.exists(), f"Child failed before claim; return code={proc.poll()}"
        assert ready.read_text(encoding="utf-8") == job["job_id"]
    finally:
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate(timeout=5)
    reopened = RenderJobRepository(database)
    assert reopened.get_job(job["job_id"])["status"] == "SUBMITTING"
    assert reopened.get_job(job["job_id"])["job_id"] == job["job_id"]
    with reopened.connection() as db:
        db.execute(
            "UPDATE render_job_leases SET expires_at=? WHERE job_id=?",
            ((datetime.now(UTC) - timedelta(seconds=1)).isoformat(), job["job_id"]),
        )
    crashed = WorkerFencing(reopened).inspect_crashed("crash_project")
    assert len(crashed) == 1
    assert crashed[0]["requires_reconciliation"] is True
    assert crashed[0]["safe_to_resubmit"] is False
    assert reopened.get_job(job["job_id"])["status"] == "SUBMITTING"
