import shutil
import subprocess
from datetime import datetime,timedelta,timezone
import pytest
from orchestration.render_job_repository import RenderJobRepository,JobRepositoryError
from orchestration.render_worker_lease import WorkerLeaseManager
from orchestration.render_completion import RenderCompletion

@pytest.fixture
def env(tmp_path):
    repo=RenderJobRepository(tmp_path/'jobs.sqlite3');leases=WorkerLeaseManager(repo)
    job=repo.create_job(project_id='p',scene_id='s',provider='mock',model='test',request={})
    repo.transition(job['job_id'],'QUEUED');claim=leases.claim_next('w')
    for state in ('RUNNING','DOWNLOADING','VALIDATING'):repo.transition(job['job_id'],state)
    return repo,job['job_id'],claim,RenderCompletion(repo),tmp_path

@pytest.fixture
def mp4(tmp_path):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):pytest.skip('FFmpeg required')
    path=tmp_path/'clip.mp4'
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','lavfi','-i',
        'color=c=red:s=160x120:r=10:d=1','-c:v','mpeg4',str(path)],check=True,timeout=30)
    return path

def test_valid_mp4_completes(env,mp4):
    repo,j,claim,service,_=env
    assert service.complete(j,claim['lease_token'],mp4)['status']=='COMPLETED'
    assert repo.get_job(j)['status']=='COMPLETED'

def test_invalid_mp4_never_completes(env):
    repo,j,claim,service,root=env
    bad=root/'bad.mp4';bad.write_bytes(b'invalid')
    with pytest.raises(JobRepositoryError,match='validation failed'):service.complete(j,claim['lease_token'],bad)
    assert repo.get_job(j)['status']=='VALIDATING'

def test_wrong_token_rejected(env,mp4):
    repo,j,claim,service,_=env
    with pytest.raises(JobRepositoryError,match='lease'):service.complete(j,'wrong',mp4)
    assert repo.get_job(j)['status']=='VALIDATING'

def test_expired_lease_rejected(env,mp4):
    repo,j,claim,service,_=env
    with repo.connection() as db:
        db.execute('UPDATE render_job_leases SET expires_at=? WHERE job_id=?',
                   ((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),j))
    with pytest.raises(JobRepositoryError,match='lease'):service.complete(j,claim['lease_token'],mp4)

def test_completion_event_once(env,mp4):
    repo,j,claim,service,_=env
    service.complete(j,claim['lease_token'],mp4)
    with pytest.raises(JobRepositoryError):service.complete(j,claim['lease_token'],mp4)
    assert [e['new_status'] for e in repo.events(j)].count('COMPLETED')==1
