import sqlite3
from datetime import datetime, timedelta, timezone
import pytest
from orchestration.render_job_repository import RenderJobRepository, JobRepositoryError
from orchestration.render_job_queue import RenderJobQueue
from orchestration.render_worker_lease import WorkerLeaseManager

@pytest.fixture
def setup(tmp_path):
    repo = RenderJobRepository(tmp_path / 'jobs.sqlite3')
    queue = RenderJobQueue(repo)
    lease = WorkerLeaseManager(repo)
    return repo, queue, lease

def add(setup, scene, project='p1', priority=100):
    repo, queue, _ = setup
    job = repo.create_job(project_id=project, scene_id=scene, provider='mock', model='test', request={'scene':scene}, priority=priority)
    queue.enqueue(job['job_id'])
    return job

def test_claim_moves_to_submitting(setup):
    j=add(setup,'s1'); claim=setup[2].claim_next('w1')
    assert claim['job_id']==j['job_id'] and setup[0].get_job(j['job_id'])['status']=='SUBMITTING'

def test_second_worker_cannot_claim_same_job(setup):
    add(setup,'s1'); setup[2].claim_next('w1'); assert setup[2].claim_next('w2') is None

def test_claim_priority(setup):
    add(setup,'low',priority=200); high=add(setup,'high',priority=10)
    assert setup[2].claim_next('w')['job_id']==high['job_id']

def test_project_isolation(setup):
    add(setup,'a','p1'); b=add(setup,'b','p2')
    assert setup[2].claim_next('w',project_id='p2')['job_id']==b['job_id']

def test_heartbeat_renews(setup):
    add(setup,'a'); c=setup[2].claim_next('w'); assert setup[2].heartbeat(c['job_id'],c['lease_token'])

def test_wrong_token_rejected(setup):
    add(setup,'a'); c=setup[2].claim_next('w')
    with pytest.raises(JobRepositoryError): setup[2].heartbeat(c['job_id'],'wrong')

def test_release_requires_token(setup):
    add(setup,'a'); c=setup[2].claim_next('w')
    with pytest.raises(JobRepositoryError): setup[2].release(c['job_id'],'wrong')
    setup[2].release(c['job_id'],c['lease_token'])

def test_release_does_not_requeue(setup):
    add(setup,'a'); c=setup[2].claim_next('w'); setup[2].release(c['job_id'],c['lease_token'])
    assert setup[0].get_job(c['job_id'])['status']=='SUBMITTING'

def test_expired_lease_not_requeued(setup):
    add(setup,'a'); c=setup[2].claim_next('w')
    with setup[0].connection() as db:
        db.execute('UPDATE render_job_leases SET expires_at=? WHERE job_id=?', ((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),c['job_id']))
    assert len(setup[2].expired())==1
    assert setup[2].claim_next('w2') is None
    assert setup[0].get_job(c['job_id'])['status']=='SUBMITTING'

def test_expired_heartbeat_rejected(setup):
    add(setup,'a'); c=setup[2].claim_next('w')
    with setup[0].connection() as db:
        db.execute('UPDATE render_job_leases SET expires_at=?', ((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),))
    with pytest.raises(JobRepositoryError): setup[2].heartbeat(c['job_id'],c['lease_token'])

def test_invalid_worker_rejected(setup):
    with pytest.raises(JobRepositoryError): setup[2].claim_next('')

def test_claim_history_once(setup):
    j=add(setup,'a'); setup[2].claim_next('w')
    assert [e['new_status'] for e in setup[0].events(j['job_id'])]==['PENDING','QUEUED','SUBMITTING']
