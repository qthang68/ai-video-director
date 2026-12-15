"""Render Safety v3: offline tests, never contact Gemini or real projects."""
from unittest.mock import patch
import pytest
from persistent_batch_state import read, write, acknowledge
from persistent_batch_lock import acquire, release
from batch_history import list_history
from batch_render_service import render_batch


def test_paid_authorization_required():
    with patch('batch_render_service.render_one_scene') as api:
        with pytest.raises(PermissionError):
            render_batch('offline', authorize_paid_requests=False)
        api.assert_not_called()


def test_state_survives_reload(tmp_path):
    write(tmp_path, 'SUBMITTED', batch_id='batch-1', job_ids=['scene_001'])
    assert read(tmp_path)['job_ids'] == ['scene_001']


def test_corrupt_state_requires_review(tmp_path):
    p=tmp_path/'jobs'/'batch_state.json';p.parent.mkdir()
    p.write_text('broken',encoding='utf-8')
    assert read(tmp_path)['phase']=='REVIEW_REQUIRED'


def test_active_batch_cannot_acknowledge(tmp_path):
    write(tmp_path,'RUNNING',batch_id='batch-1')
    with pytest.raises(RuntimeError): acknowledge(tmp_path)


def test_completed_batch_archived_before_clear(tmp_path):
    write(tmp_path,'COMPLETED',batch_id='batch-1',results=[])
    acknowledge(tmp_path)
    assert read(tmp_path) is None
    assert len(list_history(tmp_path))==1
    assert list_history(tmp_path)[0]['batch_id']=='batch-1'


def test_acknowledge_blocked_while_lock_held(tmp_path):
    write(tmp_path,'COMPLETED',batch_id='batch-1')
    token=acquire(tmp_path,['scene_001'])
    try:
        with pytest.raises(RuntimeError): acknowledge(tmp_path)
        assert read(tmp_path) is not None
    finally: release(tmp_path,token)


def test_invalid_batch_phase_rejected(tmp_path):
    with pytest.raises(ValueError): write(tmp_path,'UNKNOWN')


def test_existing_state_blocks_render_before_api(tmp_path):
    write(tmp_path,'SUBMITTED',batch_id='batch-1')
    with patch('batch_render_service.get_project',return_value=tmp_path), patch('batch_render_service.render_one_scene') as api:
        with pytest.raises(RuntimeError,match='Persistent batch state'):
            render_batch('offline',authorize_paid_requests=True)
        api.assert_not_called()


def test_existing_lock_blocks_render_before_api(tmp_path):
    token=acquire(tmp_path,['scene_001'])
    try:
        with patch('batch_render_service.get_project',return_value=tmp_path), patch('batch_render_service.render_one_scene') as api:
            with pytest.raises(RuntimeError,match='Batch lock exists'):
                render_batch('offline',authorize_paid_requests=True)
            api.assert_not_called()
    finally: release(tmp_path,token)
