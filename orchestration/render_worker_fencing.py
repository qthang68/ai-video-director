"""Fenced state updates and read-only crash inspection for V3 SQLite jobs."""
from __future__ import annotations
import secrets
from datetime import datetime, timezone
from orchestration.render_job_repository import JobRepositoryError, TRANSITIONS
from orchestration.render_worker_lease import WorkerLeaseManager

class WorkerFencing:
    def __init__(self, repo):
        self.repo = repo
        WorkerLeaseManager(repo)

    def transition(self, job_id, lease_token, new_status, *, detail='fenced update'):
        if not isinstance(lease_token, str) or not lease_token:
            raise JobRepositoryError('Lease token required')
        with self.repo.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('''SELECT j.status,l.lease_token,l.expires_at
                FROM render_jobs j LEFT JOIN render_job_leases l ON l.job_id=j.job_id
                WHERE j.job_id=?''', (job_id,)).fetchone()
            now = datetime.now(timezone.utc)
            if not row or not row['lease_token'] or not secrets.compare_digest(row['lease_token'], lease_token):
                raise JobRepositoryError('Worker fencing: invalid lease')
            if datetime.fromisoformat(row['expires_at']) <= now:
                raise JobRepositoryError('Worker fencing: expired lease')
            old = row['status']
            if new_status not in TRANSITIONS.get(old, set()):
                raise JobRepositoryError(f'Illegal transition: {old} -> {new_status}')
            stamp = now.isoformat()
            db.execute('UPDATE render_jobs SET status=?,updated_at=? WHERE job_id=?', (new_status,stamp,job_id))
            db.execute('INSERT INTO render_job_events(job_id,old_status,new_status,created_at,detail) VALUES (?,?,?,?,?)',
                       (job_id,old,new_status,stamp,detail))
            return {'job_id':job_id,'status':new_status}

    def inspect_crashed(self, project_id=None):
        with self.repo.connection() as db:
            sql = '''SELECT j.job_id,j.project_id,j.status,l.worker_id,l.expires_at
                FROM render_job_leases l JOIN render_jobs j ON j.job_id=l.job_id
                WHERE l.expires_at<=?'''
            args = [datetime.now(timezone.utc).isoformat()]
            if project_id is not None:
                sql += ' AND j.project_id=?'
                args.append(project_id)
            return [{**dict(row),'safe_to_resubmit':False,'requires_reconciliation':True}
                    for row in db.execute(sql,args)]
