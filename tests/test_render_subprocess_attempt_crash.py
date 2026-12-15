"""Real child-process termination after persisting attempt + mock remote ID.
Uses only tmp_path SQLite and a mock identity; never contacts a provider.
"""
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from orchestration.render_job_repository import RenderJobRepository
from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_worker_fencing import WorkerFencing
from orchestration.render_attempt_recovery import AttemptRecovery


def test_terminated_child_preserves_attempt_remote_and_budget(tmp_path):
    db_path = tmp_path / 'render.sqlite3'
    ready_path = tmp_path / 'ready.txt'
    repo = RenderJobRepository(db_path)
    job = repo.create_job(project_id='p', scene_id='s', provider='mock',
                          model='test', request={'prompt': 'scene'})
    repo.transition(job['job_id'], 'QUEUED')
    cost = RenderCostGuard(repo)
    cost.set_limits('p', project_budget='5.00', daily_budget='5.00', per_job_budget='2.00')
    cost.reserve(job['job_id'], '1.00', confirmed=True)

    child_code = '''import sys,time
from pathlib import Path
from orchestration.render_job_repository import RenderJobRepository
from orchestration.render_atomic_claim import AtomicReservedClaim
from orchestration.render_attempt_repository import RenderAttemptRepository
repo=RenderJobRepository(sys.argv[1])
claim=AtomicReservedClaim(repo).claim_next('child-worker',project_id='p')
if claim is None: sys.exit(3)
attempts=RenderAttemptRepository(repo)
aid=attempts.create(claim['job_id'])
attempts.bind_remote(aid,'mock-remote-123')
Path(sys.argv[2]).write_text(aid+'\\n'+claim['lease_token'],encoding='utf-8')
while True: time.sleep(1)
'''
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join(filter(None, (str(root), env.get('PYTHONPATH'))))
    proc = subprocess.Popen([sys.executable, '-c', child_code, str(db_path), str(ready_path)],
                            cwd=str(root), env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 20
        while not ready_path.exists() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert ready_path.exists(), f'Child did not persist attempt; exit={proc.poll()}'
        attempt_id, token = ready_path.read_text(encoding='utf-8').splitlines()
    finally:
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate(timeout=5)

    reopened = RenderJobRepository(db_path)
    assert reopened.get_job(job['job_id'])['status'] == 'SUBMITTING'
    attempt = RenderAttemptRepository(reopened).get(attempt_id)
    assert attempt['job_id'] == job['job_id']
    assert attempt['provider_job_id'] == 'mock-remote-123'
    with reopened.connection() as conn:
        reservation = conn.execute('SELECT state,reserved FROM cost_reservations WHERE job_id=?',
                                   (job['job_id'],)).fetchone()
        assert reservation['state'] == 'RESERVED' and reservation['reserved'] == '1.00'
        conn.execute('UPDATE render_job_leases SET expires_at=? WHERE job_id=?',
                     ((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),job['job_id']))
    assert WorkerFencing(reopened).inspect_crashed('p')[0]['safe_to_resubmit'] is False
    assert AttemptRecovery(reopened).inspect(attempt_id)['retry_authorized'] is False
    assert reopened.get_job(job['job_id'])['status'] == 'SUBMITTING'
