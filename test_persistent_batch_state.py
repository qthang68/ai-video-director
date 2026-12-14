"""Offline tests for persistent batch state and lock, no Gemini calls.
Run: py test_persistent_batch_state.py
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from persistent_batch_state import read, write, acknowledge
from persistent_batch_lock import acquire, release, read_lock

class PersistentBatchStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name)
        (self.project / 'jobs').mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def test_completed_survives_reload(self):
        write(self.project, 'RUNNING', job_ids=['scene_003'])
        write(self.project, 'COMPLETED', results=[{'job_id':'scene_003','success':True}])
        self.assertEqual(read(self.project)['phase'], 'COMPLETED')
        self.assertEqual(len(read(self.project)['results']), 1)

    def test_running_cannot_be_acknowledged(self):
        write(self.project, 'RUNNING', job_ids=['scene_003'])
        with self.assertRaises(RuntimeError):
            acknowledge(self.project)
        self.assertEqual(read(self.project)['phase'], 'RUNNING')

    def test_failed_requires_review_before_acknowledge(self):
        write(self.project, 'FAILED', results=[{'job_id':'scene_003','success':False}])
        self.assertEqual(read(self.project)['phase'], 'FAILED')
        acknowledge(self.project)
        self.assertIsNone(read(self.project))

    def test_lock_blocks_duplicate(self):
        token = acquire(self.project, ['scene_003'])
        try:
            with self.assertRaises(FileExistsError):
                acquire(self.project, ['scene_004'])
        finally:
            release(self.project, token)
        self.assertIsNone(read_lock(self.project))

    def test_batch_requires_authorization_without_api(self):
        from batch_render_service import render_batch
        with patch('batch_render_service.render_one_scene') as api:
            with self.assertRaises(PermissionError):
                render_batch('anything', authorize_paid_requests=False)
            api.assert_not_called()

if __name__ == '__main__':
    unittest.main(verbosity=2)
