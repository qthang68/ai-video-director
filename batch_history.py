"""Durable per-project batch history. Append before acknowledging state."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from persistent_batch_lock import read_lock


def history_path(project):
    return Path(project) / 'jobs' / 'batch_history.jsonl'


def list_history(project):
    path = history_path(project)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def archive_state(project, state):
    if read_lock(project) is not None:
        raise RuntimeError('Cannot archive while persistent batch lock exists')
    if state.get('phase') in ('RUNNING', 'SUBMITTED'):
        raise RuntimeError('Cannot archive an active batch')
    if not state.get('batch_id'):
        raise ValueError('Batch ID is required for history')
    path = history_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    if any(row.get('batch_id') == state['batch_id'] for row in list_history(project)):
        return False
    record = dict(state, archived_at=datetime.now(timezone.utc).isoformat())
    with path.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    return True
