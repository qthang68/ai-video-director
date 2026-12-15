"""C7 tests use temporary SQLite; dashboard is read-only."""

import pytest
from streamlit.testing.v1 import AppTest

from orchestration.render_job_repository import RenderJobRepository
from streamlit_render_dashboard_v3 import read_dashboard


@pytest.fixture
def database(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    repo.create_job(
        project_id="p1", scene_id="scene_001", provider="mock", model="test", request={}
    )
    repo.create_job(
        project_id="p2", scene_id="scene_002", provider="mock", model="test", request={}
    )
    return repo.database


def test_missing_database_read_only(tmp_path):
    path = tmp_path / "missing.sqlite3"
    assert not read_dashboard(path, "p1")["available"]
    assert not path.exists()


def test_project_isolation(database):
    result = read_dashboard(database, "p1")
    assert result["available"] and len(result["jobs"]) == 1
    assert result["jobs"][0]["scene_id"] == "scene_001"


def test_counts(database):
    result = read_dashboard(database, "p1")
    assert result["counts"]["PENDING"] == 1


def test_dashboard_apptest(database):
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    script = (
        f"import sys\nsys.path.insert(0,{str(root)!r})\n"
        "from streamlit_render_dashboard_v3 import show_render_dashboard_v3\n"
        f'show_render_dashboard_v3("p1",{str(database)!r})\n'
    )
    at = AppTest.from_string(script, default_timeout=20).run()
    assert not at.exception
    assert any("Render Dashboard V3" in x.value for x in at.subheader)
