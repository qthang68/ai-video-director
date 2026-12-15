"""C3.4 fenced MP4 completion gate. No provider calls; never trusts mock bytes.
Install as orchestration/render_completion.py.
"""
from __future__ import annotations
import secrets
from datetime import datetime, timezone
from pathlib import Path
from orchestration.render_job_repository import RenderJobRepository, JobRepositoryError
from orchestration.render_mp4_validator import validate_mp4

class RenderCompletion:
    def __init__(self, repository: RenderJobRepository):
        self.repo = repository

    def complete(self, job_id: str, lease_token: str, mp4_path: str | Path, *, require_audio=False):
        """Validate outside lock, then recheck lease + state atomically before commit."""
        result = validate_mp4(mp4_path, require_audio=require_audio)
        if not result.valid:
            raise JobRepositoryError('MP4 validation failed: ' + '; '.join(result.errors))
        with self.repo.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('''SELECT j.status,l.lease_token,l.expires_at
                FROM render_jobs j LEFT JOIN render_job_leases l ON j.job_id=l.job_id
                WHERE j.job_id=?''', (job_id,)).fetchone()
            instant = datetime.now(timezone.utc)
            if (not row or not isinstance(lease_token, str) or not row['lease_token']
                or not secrets.compare_digest(row['lease_token'], lease_token)
                or datetime.fromisoformat(row['expires_at']) <= instant):
                raise JobRepositoryError('Invalid or expired worker lease')
            if row['status'] != 'VALIDATING':
                raise JobRepositoryError('Job must be VALIDATING before completion')
            db.execute("UPDATE render_jobs SET status='COMPLETED',output_path=?,updated_at=? WHERE job_id=?",
                       (str(Path(mp4_path).resolve()), instant.isoformat(), job_id))
            db.execute('''INSERT INTO render_job_events(job_id,old_status,new_status,created_at,detail)
                VALUES (?,'VALIDATING','COMPLETED',?,?)''',
                (job_id, instant.isoformat(), 'FFprobe validation passed'))
            return self.repo.get_job(job_id) if False else {'job_id':job_id,'status':'COMPLETED','validation':result}
