"""Additional C3.2 regression tests; run alongside existing C3 tests."""
from concurrent.futures import ThreadPoolExecutor
import pytest
from orchestration.render_job_repository import RenderJobRepository
from orchestration.render_job_queue import RenderJobQueue
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_provider import MockRenderProvider
from orchestration.render_worker import RenderWorker

@pytest.fixture
def env(tmp_path):
    repo=RenderJobRepository(tmp_path/'jobs.sqlite3')
    cost=RenderCostGuard(repo)
    cost.set_limits('p',project_budget='10.00',daily_budget='10.00',per_job_budget='2.00')
    return repo,RenderJobQueue(repo),cost

def add(env,scene,reserve=False):
    repo,queue,cost=env
    j=repo.create_job(project_id='p',scene_id=scene,provider='mock',model='test',request={'scene':scene})
    queue.enqueue(j['job_id'])
    if reserve:cost.reserve(j['job_id'],'1.00',confirmed=True)
    return j['job_id']

def test_unreserved_high_priority_not_claimed(env):
    a=add(env,'a');b=add(env,'b',True)
    provider=MockRenderProvider();result=RenderWorker(env[0],provider).run_once('w')
    assert result['job_id']==b and provider.calls==1
    assert env[0].get_job(a)['status']=='QUEUED'

def test_two_workers_claim_one_job_once(env):
    j=add(env,'a',True);provider=MockRenderProvider()
    def run(i):return RenderWorker(env[0],provider).run_once(f'w{i}')
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(run,range(2)))
    assert sum(r is not None for r in results)==1
    assert provider.calls==1
    assert env[0].get_job(j)['status']=='SUBMITTING'

def test_no_reservation_no_call(env):
    add(env,'a');provider=MockRenderProvider()
    assert RenderWorker(env[0],provider).run_once('w') is None
    assert provider.calls==0
