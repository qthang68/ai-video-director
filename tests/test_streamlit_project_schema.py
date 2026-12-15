"""V3.0-A5 AppTest on a temporary legacy project; no production writes."""
import json
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "demo_project"
    (root / "output").mkdir(parents=True)
    (root / "project.json").write_text(json.dumps({
        "title": "Demo", "topic": "Demo", "language": "English",
        "description": "Example", "duration_seconds": 10, "resolution": "720p",
        "created_at": "2026-12-13T03:56:35+00:00", "scene_count": 1,
    }), encoding="utf-8")
    (root / "output" / "render_manifest.json").write_text(
        json.dumps({"scenes": {"scene_001": {"status": "completed"}}}), encoding="utf-8")
    return root


def launch(project, allow_writes=False):
    script = (
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from pathlib import Path\n"
        "from streamlit_project_schema import show_project_schema_manager\n"
        f"show_project_schema_manager(Path({str(project)!r}), allow_writes={allow_writes!r})\n"
    )
    at = AppTest.from_string(script, default_timeout=20).run()
    assert not at.exception, [str(getattr(e, "message", e)) for e in at.exception]
    return at


def test_schema_panel_starts_read_only(project):
    at = launch(project)
    assert any("Project Schema Manager V3" in e.value for e in at.subheader)
    assert not (project / "project_v3.json").exists()
    assert not any(b.label == "Execute V3 migration" for b in at.button)


def test_schema_preview_does_not_write(project):
    at = launch(project)
    original = (project / "project.json").read_bytes()
    next(b for b in at.button if b.label == "Preview V3 migration").click().run()
    assert not at.exception
    assert not (project / "project_v3.json").exists()
    assert (project / "project.json").read_bytes() == original


def test_schema_read_only_rerun(project):
    at = launch(project)
    at.run()
    assert not at.exception
    assert not (project / "backups").exists()


def test_migration_requires_exact_confirmation(project):
    at = launch(project, allow_writes=True)
    next(b for b in at.button if b.label == "Execute V3 migration").click().run()
    assert not at.exception
    assert not (project / "project_v3.json").exists()


def test_confirmed_migration_writes_only_temp_project(project):
    at = launch(project, allow_writes=True)
    original = (project / "project.json").read_bytes()
    next(t for t in at.text_input if "MIGRATE demo_project" in t.label).set_value("MIGRATE demo_project")
    next(b for b in at.button if b.label == "Execute V3 migration").click().run()
    assert not at.exception
    assert (project / "project_v3.json").is_file()
    assert (project / "project.json").read_bytes() == original
