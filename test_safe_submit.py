"""Offline Safe Submit tests. Run: py test_safe_submit.py
No Gemini API calls. Uses mocks and temporary folders only.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from persistent_batch_lock import acquire, release, read_lock


class SafeSubmitTests(unittest.TestCase):
    def test_atomic_lock_blocks_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            token = acquire(project, ['scene_003'])
            try:
                self.assertEqual(read_lock(project)['status'], 'RUNNING')
                with self.assertRaises(FileExistsError):
                    acquire(project, ['scene_003'])
            finally:
                release(project, token)
            self.assertIsNone(read_lock(project))

    def test_wrong_owner_cannot_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            token = acquire(project, ['scene_003'])
            with self.assertRaises(RuntimeError):
                release(project, 'wrong-token')
            self.assertIsNotNone(read_lock(project))
            release(project, token)

    def test_batch_authorization_blocks_before_api(self):
        from batch_render_service import render_batch
        with patch('batch_render_service.render_one_scene') as api:
            with self.assertRaises(PermissionError):
                render_batch('test', authorize_paid_requests=False)
            api.assert_not_called()

    def test_ui_submit_callback_is_one_shot(self):
        import sys
        from types import SimpleNamespace
        state = {}
        fake = SimpleNamespace(session_state=state)
        with patch.dict(sys.modules, {'streamlit': fake}):
            import importlib
            import streamlit_batch_ui
            importlib.reload(streamlit_batch_ui)
            streamlit_batch_ui._submit('test')
            self.assertEqual(state['safe_batch_test_phase'], 'SUBMITTED')
            state['safe_batch_test_ticket'] = {'ids': ['scene_003']}
            streamlit_batch_ui._submit('test')
            self.assertEqual(state['safe_batch_test_ticket']['ids'], ['scene_003'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
