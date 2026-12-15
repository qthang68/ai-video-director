"""Phase 0: real QC -> selected video persistence, isolated from real projects.

Run: python -m pytest tests/test_qc_movie_integration.py -v -rs

Only FFprobe is mocked. QC and version selection are saved by the REAL
video_version_manager functions under pytest's tmp_path. No merge is run.
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
SCENE = "scene_001"
BASE = "video.mp4"
ALT = "video_alternative.mp4"


@pytest.fixture
def env(tmp_path):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import streamlit_video_versions as ui
    import video_version_manager as manager

    project = tmp_path / "qc_movie_integration"
    folder = project / "scenes" / SCENE
    folder.mkdir(parents=True)
    # Byte placeholders are safe because media probing is mocked.
    (folder / BASE).write_bytes(b"base-video-test-only")
    (folder / ALT).write_bytes(b"alternate-video-test-only")
    return project, ui, manager


def _script(project):
    return (
        "import sys\n"
        "from pathlib import Path\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from streamlit_video_versions import show_video_versions\n"
        f"show_video_versions(Path({str(project)!r}), {SCENE!r})\n"
    )


def _start(project, ui):
    with patch.object(
        ui,
        "probe",
        return_value={
            "duration_seconds": 5.0,
            "width": 1280,
            "height": 720,
            "has_audio": True,
        },
    ):
        at = AppTest.from_string(_script(project), default_timeout=20).run()
    _no_errors(at)
    return at


def _no_errors(at):
    errors = [str(getattr(e, "message", e)) for e in at.exception]
    assert not errors, f"Streamlit exceptions: {errors}"


def _widget(at, group, label):
    matches = [w for w in getattr(at, group) if getattr(w, "label", None) == label]
    assert len(matches) == 1, (
        f"Expected one {group} {label!r}; found "
        f"{[(w.key, getattr(w, 'label', None)) for w in getattr(at, group)]}"
    )
    return matches[0]


def _submit(at, ui, approved):

    if approved:
        # All five QC checks must pass
        qc_checks = [
            "mp4_validation",
            "narration",
            "on_screen_text",
            "visual_quality",
            "audio_quality",
        ]

        for check in qc_checks:
            _widget(at, "selectbox", check).set_value("PASS")

        _widget(at, "selectbox", "Overall QC").set_value("PASS")

    _widget(at, "checkbox", "Approved and Use this version for merge").set_value(
        approved
    )

    _widget(at, "button", "Save version QC").click()

    with patch.object(
        ui,
        "probe",
        return_value={
            "duration_seconds": 5.0,
            "width": 1280,
            "height": 720,
            "has_audio": True,
        },
    ):
        at.run()

    _no_errors(at)

    errors = [w.value for w in at.error]

    assert not errors, f"QC submission failed: {errors}"


def _choose_version(at, ui, name):
    selector = _widget(at, "selectbox", "Version to inspect")
    assert name in selector.options, f"Missing {name}: {selector.options}"
    selector.set_value(name)
    with patch.object(
        ui,
        "probe",
        return_value={
            "duration_seconds": 5.0,
            "width": 1280,
            "height": 720,
            "has_audio": True,
        },
    ):
        at.run()
    _no_errors(at)
    assert _widget(at, "selectbox", "Version to inspect").value == name


def test_approved_qc_persists_movie_selection(env):
    project, ui, manager = env
    at = _start(project, ui)
    _choose_version(at, ui, ALT)
    _submit(at, ui, True)
    print("Selected version:", manager.selected(project, SCENE))

    print("QC record:", manager.version_qc(project, SCENE, ALT))
    assert manager.selected(project, SCENE) == ALT
    qc = manager.version_qc(project, SCENE, ALT)
    assert qc.get("approved_for_merge") is True


def test_unapproved_qc_does_not_replace_movie_selection(env):
    project, ui, manager = env
    manager.save_selection(project, SCENE, BASE)
    at = _start(project, ui)
    _choose_version(at, ui, ALT)
    _submit(at, ui, False)
    assert manager.selected(project, SCENE) == BASE
    qc = manager.version_qc(project, SCENE, ALT)
    assert qc.get("approved_for_merge") is False


def test_qc_selection_stays_inside_temporary_project(env, tmp_path):
    project, ui, manager = env
    other = tmp_path / "other_project"
    other_scene = other / "scenes" / SCENE
    other_scene.mkdir(parents=True)
    (other_scene / BASE).write_bytes(b"other-video")
    manager.save_selection(other, SCENE, BASE)
    at = _start(project, ui)
    _choose_version(at, ui, ALT)
    _submit(at, ui, True)
    assert manager.selected(project, SCENE) == ALT
    assert manager.selected(other, SCENE) == BASE


def test_non_pass_version_cannot_be_approved(env):

    project, ui, manager = env

    at = _start(project, ui)

    _choose_version(at, ui, ALT)

    _widget(at, "checkbox", "Approved and Use this version for merge").check()

    _widget(at, "button", "Save version QC").click()

    with patch.object(
        ui,
        "probe",
        return_value={
            "duration_seconds": 5.0,
            "width": 1280,
            "height": 720,
            "has_audio": True,
        },
    ):
        at.run()

    assert manager.selected(project, SCENE) != ALT
