from datetime import datetime,timedelta,timezone
import pytest
from orchestration.render_job_repository import RenderJobRepository,JobRepositoryError
from orchestration.render_retry_manager import RetryManager

@pytest.fixture
def env(tmp_path):
    repo=RenderJobRepository(tmp_path/'jobs.sqlite3');retry=RetryManager(repo)
    j=repo.create_job(project_id='p',scene_id='s',provider='mock',model='test',request={})
    repo.transition(j['job_id'],'QUEUED');repo.transition(j['job_id'],'SUBMITTING')
    return repo,retry,j['job_id']

def test_reconciliation_required(env):
    _,r,j=env
    with pytest.raises(JobRepositoryError,match='reconciliation'):r.schedule(j,'HTTP_503')
def test_fatal_not_retried(env):
    _,r,j=env
    with pytest.raises(JobRepositoryError):r.schedule(j,'AUTH',reconciled=True)
def test_schedules_reconciled(env):
    repo,r,j=env;r.schedule(j,'HTTP_503',reconciled=True)
    assert repo.get_job(j)['status']=='RETRY_WAITING'
def test_not_due_immediately(env):
    _,r,j=env;r.schedule(j,'HTTP_503',reconciled=True)
    assert r.due()==[]
def test_due_then_requeue(env):
    repo,r,j=env;r.schedule(j,'HTTP_503',reconciled=True)
    future=datetime.now(timezone.utc)+timedelta(days=1)
    assert r.due(future)[0]['job_id']==j
    r.requeue_due(j,at=future)
    assert repo.get_job(j)['status']=='QUEUED'
def test_early_requeue_refused(env):
    _,r,j=env;r.schedule(j,'HTTP_503',reconciled=True)
    with pytest.raises(JobRepositoryError):r.requeue_due(j)
def test_invalid_jitter(env):
    _,r,j=env
    with pytest.raises(JobRepositoryError):r.schedule(j,'HTTP_503',reconciled=True,jitter=2)
def test_retry_audit(env):
    repo,r,j=env;r.schedule(j,'HTTP_429',reconciled=True)
    assert repo.events(j)[-1]['new_status']=='RETRY_WAITING'
