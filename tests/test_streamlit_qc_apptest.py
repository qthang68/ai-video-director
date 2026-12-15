"""Isolated QC Approval AppTest for AI Video Director (Phase 0).

Add this file alongside test_streamlit_apptest.py. It does not touch any real
project, MP4, QC record, or Movie Studio selection. Uses a tmp_path project,
mock MP4 probing, and in-memory spies for save operations.
"""

from pathlib import Path
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
SCENE = "scene_001"
VERSION = "video.mp4"


def _script(project):
    # from_string uses an isolated Streamlit script, not the main app.
    return (
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from pathlib import Path\n"
        "from streamlit_video_versions import show_video_versions\n"
        f"show_video_versions(Path({str(project)!r}), {SCENE!r})\n"
    )


@pytest.fixture
def qc_app(tmp_path):
    project = tmp_path / "qc_test_project"
    scene_dir = project / "scenes" / SCENE
    scene_dir.mkdir(parents=True)
    (scene_dir / VERSION).write_bytes(b"isolated-test-mp4-placeholder")

    # Patch module-level functions, so no real metadata or selection is saved.
    # Real CHECKS and widget layout remain in use.
    import sys

    sys.path.insert(0, str(ROOT)) if str(ROOT) not in sys.path else None
    import streamlit_video_versions as ui

    saved_qc = []
    saved_selection = []
    qc_record = {"overall_qc": "NOT_REVIEWED", "approved_for_merge": False}

    def record_qc(*args):
        saved_qc.append(args)
        qc_record["overall_qc"] = args[-2]
        qc_record["approved_for_merge"] = args[-1]

    def record_selection(*args):
        saved_selection.append(args)

    def fake_probe(_path):
        return {
            "duration_seconds": 5.0,
            "width": 1280,
            "height": 720,
            "has_audio": True,
        }

    with (
        patch.object(ui, "versions", return_value=[VERSION]),
        patch.object(ui, "selected", return_value=VERSION),
        patch.object(ui, "version_qc", side_effect=lambda *args: dict(qc_record)),
        patch.object(ui, "save_version_qc", side_effect=record_qc),
        patch.object(ui, "save_selection", side_effect=record_selection),
        patch.object(ui, "probe", side_effect=fake_probe),
    ):
        at = AppTest.from_string(_script(project), default_timeout=20).run()
        assert not at.exception, [str(e.message) for e in at.exception]
        yield at, saved_qc, saved_selection


def _approve_checkbox(at):
    matches = [
        w for w in at.checkbox if "Approved and Use this version for merge" in w.label
    ]
    assert len(matches) == 1, (
        f"QC approval checkbox missing: {[w.label for w in at.checkbox]}"
    )
    return matches[0]


def _submit(at):
    buttons = [w for w in at.button if w.label == "Save version QC"]
    assert len(buttons) == 1, (
        f"QC submit button missing: {[w.label for w in at.button]}"
    )
    buttons[0].click().run()
    assert not at.exception, [str(e.message) for e in at.exception]


def test_qc_editor_renders_without_exception(qc_app):
    at, qc_saves, selection_saves = qc_app
    assert _approve_checkbox(at).value is False
    assert any(w.label == "Save version QC" for w in at.button)
    assert not qc_saves and not selection_saves


def test_qc_unapproved_does_not_select_movie_version(qc_app):
    at, qc_saves, selection_saves = qc_app
    _approve_checkbox(at).uncheck().run()
    _submit(at)
    assert len(qc_saves) == 1
    assert qc_saves[0][-1] is False
    assert selection_saves == [], "Unapproved QC must not change Movie Studio selection"


def test_qc_approved_selects_movie_version(qc_app):
    at, qc_saves, selection_saves = qc_app

    _approve_checkbox(at).check()

    _submit(at)

    assert len(qc_saves) == 1
    assert qc_saves[0][-1] is True

    assert len(selection_saves) == 1
    assert selection_saves[0][1:] == (SCENE, VERSION)
    assert len(qc_saves) == 1
    assert qc_saves[0][-1] is True
    assert len(selection_saves) == 1
    assert selection_saves[0][1:] == (SCENE, VERSION)
