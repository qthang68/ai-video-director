"""Phase 0: Movie Studio read-only AppTest + isolated version-selection checks.

Place in tests/. Does not click render/merge/export/approval buttons or write
inside projects/. Selection manager checks write only to pytest tmp_path.

Important: these are boundary regression checks, NOT a full end-to-end movie
merge test. Real Movie Studio merge integration requires the actual studio API.
"""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "streamlit_app.py"


def _errors(at):
    return [str(getattr(error, "message", error)) for error in at.exception]


@pytest.fixture
def studio_app():
    assert APP.is_file(), f"Missing entrypoint: {APP}"
    at = AppTest.from_file(str(APP), default_timeout=20).run()
    assert not _errors(at), _errors(at)
    buttons = [w for w in at.button if w.key == "nav_Movie Studio"]
    assert len(buttons) == 1, "Movie Studio navigation button not found"
    buttons[0].click().run()
    assert not _errors(at), _errors(at)
    return at


def _visible_text(at):
    return "\n".join(
        str(getattr(w, "value", ""))
        for group in (
            "title",
            "header",
            "subheader",
            "caption",
            "markdown",
            "text",
            "info",
            "warning",
        )
        for w in getattr(at, group)
    )


def test_movie_studio_opens_without_exception(studio_app):
    assert "movie studio" in _visible_text(studio_app).casefold()


def test_movie_studio_rerun_without_exception(studio_app):
    studio_app.run()
    assert not _errors(studio_app), _errors(studio_app)
    assert "movie studio" in _visible_text(studio_app).casefold()


def test_movie_studio_preserves_project_on_rerun(studio_app):
    selectors = [w for w in studio_app.selectbox if w.key == "smart_project"]
    assert len(selectors) == 1
    original = selectors[0].value
    studio_app.run()
    assert not _errors(studio_app), _errors(studio_app)
    after = [w for w in studio_app.selectbox if w.key == "smart_project"]
    assert len(after) == 1
    assert after[0].value == original


@pytest.fixture
def selection_api():
    # Import the real version manager but never use production project paths.
    import sys

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from video_version_manager import save_selection, selected, versions

    return save_selection, selected, versions


def _scene(project, name, files):
    directory = project / "scenes" / name
    directory.mkdir(parents=True, exist_ok=True)
    for filename in files:
        (directory / filename).write_bytes(b"temporary-test-video")
    return directory


def test_movie_selection_isolated_between_projects(tmp_path, selection_api):
    save_selection, selected, _ = selection_api
    first = tmp_path / "project_A"
    second = tmp_path / "project_B"
    _scene(first, "scene_001", ["video.mp4", "alternate.mp4"])
    _scene(second, "scene_001", ["video.mp4", "alternate.mp4"])
    save_selection(first, "scene_001", "alternate.mp4")
    save_selection(second, "scene_001", "video.mp4")
    assert selected(first, "scene_001") == "alternate.mp4"
    assert selected(second, "scene_001") == "video.mp4"


def test_movie_selection_isolated_between_scenes(tmp_path, selection_api):
    save_selection, selected, _ = selection_api
    project = tmp_path / "project_A"
    _scene(project, "scene_001", ["video.mp4", "alternate.mp4"])
    _scene(project, "scene_002", ["video.mp4", "alternate.mp4"])
    save_selection(project, "scene_001", "alternate.mp4")
    save_selection(project, "scene_002", "video.mp4")
    assert selected(project, "scene_001") == "alternate.mp4"
    assert selected(project, "scene_002") == "video.mp4"


def test_movie_missing_mp4_not_listed_as_version(tmp_path, selection_api):
    _, _, versions = selection_api
    project = tmp_path / "project_A"
    _scene(project, "scene_001", ["video.mp4"])
    names = versions(project, "scene_001")
    assert "video.mp4" in names
    assert "missing.mp4" not in names
