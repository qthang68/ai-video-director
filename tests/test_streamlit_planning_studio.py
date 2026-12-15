"""B6 Streamlit AppTest. All file operations confined to tmp_path."""

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "demo_project"
    root.mkdir()
    (root / "project.json").write_text(
        json.dumps({"name": "demo_project"}), encoding="utf-8"
    )
    return root


def app(project, writes=False):
    script = (
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from pathlib import Path\n"
        "from streamlit_planning_studio import show_planning_studio\n"
        f"show_planning_studio(Path({str(project)!r}), allow_writes={writes!r})\n"
    )
    at = AppTest.from_string(script, default_timeout=20).run()
    assert not at.exception
    return at


def preview(at):
    next(b for b in at.button if b.label == "Preview planning").click().run()
    assert not at.exception
    return at


def test_startup_read_only(project):
    at = app(project)
    assert any("Planning Studio V3" in w.value for w in at.subheader)
    assert not (project / "story").exists()


def test_preview_is_read_only(project):
    at = preview(app(project))
    assert any("Planning validation: VALID" in w.value for w in at.success)
    assert not (project / "story").exists()


def test_preview_shows_120_scenes(project):
    at = preview(app(project))
    assert any(str(w.value) == "120" for w in at.metric)


def test_write_controls_absent_by_default(project):
    at = preview(app(project))
    assert not any(b.label == "Save planning manifests" for b in at.button)


def test_save_requires_confirmation(project):
    at = preview(app(project, writes=True))
    next(b for b in at.button if b.label == "Save planning manifests").click().run()
    assert not at.exception
    assert not (project / "story" / "outline.json").exists()


def test_confirmed_save_creates_four_manifests(project):
    at = preview(app(project, writes=True))
    next(t for t in at.text_input if "SAVE demo_project" in t.label).set_value(
        "SAVE demo_project"
    )
    next(b for b in at.button if b.label == "Save planning manifests").click().run()
    assert not at.exception
    for name in (
        "outline.json",
        "chapters.json",
        "scene_index.json",
        "narration_plan.json",
    ):
        assert (project / "story" / name).is_file()
    assert (project / "project.json").read_text(
        encoding="utf-8"
    ) == '{"name": "demo_project"}'


def test_existing_files_not_overwritten(project):
    at = preview(app(project, writes=True))
    (project / "story").mkdir()
    original = project / "story" / "outline.json"
    original.write_text("existing", encoding="utf-8")
    next(t for t in at.text_input if "SAVE demo_project" in t.label).set_value(
        "SAVE demo_project"
    )
    next(b for b in at.button if b.label == "Save planning manifests").click().run()
    assert original.read_text(encoding="utf-8") == "existing"
    assert not (project / "story" / "chapters.json").exists()


def test_validate_missing_files_reports_error(project):
    at = app(project)
    next(b for b in at.button if b.label == "Validate saved planning").click().run()
    assert at.error
