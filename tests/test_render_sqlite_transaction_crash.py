"""SQLite WAL crash tests: child is killed inside an open transaction.
No real projects or provider calls. Cross-platform Windows/Linux.
"""
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
from orchestration.render_job_repository import RenderJobRepository

CHILD = r'''
import sqlite3,sys,time
from pathlib import Path
con=sqlite3.connect(sys.argv[1],timeout=5,isolation_level=None)
con.execute('PRAGMA busy_timeout=5000')
con.execute('BEGIN IMMEDIATE')
con.execute('INSERT INTO crash_probe(label) VALUES (?)',(sys.argv[3],))
if sys.argv[4]=='commit': con.execute('COMMIT')
Path(sys.argv[2]).write_text('ready',encoding='utf-8')
while True: time.sleep(1)
'''

@pytest.fixture
def setup(tmp_path):
    path=tmp_path/'jobs.sqlite3'
    RenderJobRepository(path)
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE crash_probe(label TEXT UNIQUE NOT NULL)')
        db.execute("INSERT INTO crash_probe VALUES ('baseline')")
    return path,tmp_path

def kill_child(path,root,label,mode):
    ready=root/(label+'.ready')
    p=subprocess.Popen([sys.executable,'-c',CHILD,str(path),str(ready),label,mode],
                       stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    try:
        deadline=time.monotonic()+15
        while not ready.exists() and p.poll() is None and time.monotonic()<deadline:
            time.sleep(.05)
        assert ready.exists(),f'Child failed before checkpoint, rc={p.poll()}'
    finally:
        if p.poll() is None: p.kill()
        try: p.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill();p.communicate(timeout=5)

def rows(path):
    with sqlite3.connect(path) as db:
        return [r[0] for r in db.execute('SELECT label FROM crash_probe ORDER BY label')]

def test_uncommitted_write_rolls_back(setup):
    path,root=setup;kill_child(path,root,'uncommitted','open')
    assert rows(path)==['baseline']

def test_committed_write_survives_kill(setup):
    path,root=setup;kill_child(path,root,'committed','commit')
    assert rows(path)==['baseline','committed']

def test_wal_integrity_after_kill(setup):
    path,root=setup;kill_child(path,root,'uncommitted','open')
    with sqlite3.connect(path) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert db.execute('PRAGMA journal_mode').fetchone()[0]=='wal'

def test_unique_constraint_still_enforced_after_kill(setup):
    path,root=setup;kill_child(path,root,'uncommitted','open')
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO crash_probe VALUES ('baseline')")

def test_repository_remains_usable_after_kill(setup):
    path,root=setup;kill_child(path,root,'uncommitted','open')
    repo=RenderJobRepository(path)
    job=repo.create_job(project_id='p',scene_id='s',provider='mock',model='test',request={})
    assert repo.get_job(job['job_id'])['status']=='PENDING'
