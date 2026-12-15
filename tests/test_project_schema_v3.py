"""V3.0-A regression tests for core.project_schema.

All write tests use pytest tmp_path. No production project is modified.
Run: python -m pytest tests/test_project_schema_v3.py -v -rs
"""

import copy
import json
from pathlib import Path

import pytest

from core.project_schema import (
    ProjectRepository,
    ProjectSchemaError,
    legacy_to_v3,
    validate_v3,
)


@pytest.fixture
def legacy_project(tmp_path):
    project = tmp_path / "future_earth_2050"
    project.mkdir()
    data = {
        "name": project.name,
        "title": "Future Earth 2050",
        "topic": "Future Earth 2050",
        "description": "Sustainable cities",
        "language": "English",
        "scene_count": 1,
        "duration_seconds": 10,
        "resolution": "720p",
        "render_engine": "gemini_omni",
        "created_at": "2026-12-13T03:56:35+00:00",
    }
    (project / "project.json").write_text(json.dumps(data), encoding="utf-8")
    out = project / "output"
    out.mkdir()
    (out / "render_manifest.json").write_text(
        json.dumps({"scenes": {
            "scene_001": {"status": "completed"},
            "scene_002": {"status": "completed"},
        }}), encoding="utf-8"
    )
    return project


@pytest.fixture
def v3(legacy_project):
    document, _ = legacy_to_v3(legacy_project)
    return document


def test_load_legacy_project(legacy_project):
    doc = ProjectRepository().load(legacy_project)
    assert doc["schema_version"] == "3.0.0"
    assert doc["project_id"] == legacy_project.name
    assert doc["production"]["resolution"] == "1280x720"
    assert not (legacy_project / "project_v3.json").exists()


def test_validate_project_v3(v3, legacy_project):
    result = validate_v3(v3, legacy_project)
    assert result.valid, result.errors
    assert result.errors == []


def test_scene_count_consistency_warning(legacy_project):
    _, warnings = legacy_to_v3(legacy_project)
    assert any("scene_count=1" in warning and "2 scenes" in warning for warning in warnings)
    assert json.loads((legacy_project / "project.json").read_text())["scene_count"] == 1


def test_invalid_project_id_rejected(v3, legacy_project):
    doc = copy.deepcopy(v3)
    doc["project_id"] = "../other_project"
    result = validate_v3(doc, legacy_project)
    assert not result.valid
    assert any("project_id" in error for error in result.errors)


def test_invalid_production_values_rejected(v3, legacy_project):
    doc = copy.deepcopy(v3)
    doc["production"]["fps"] = 0
    doc["render"]["max_concurrent_jobs"] = 0
    result = validate_v3(doc, legacy_project)
    assert not result.valid
    assert len(result.errors) >= 2


def test_unsafe_relative_path_rejected(v3, legacy_project):
    for unsafe in ("../../other_project/video.mp4", "C:/Windows/temp.mp4", "/tmp/out.mp4"):
        doc = copy.deepcopy(v3)
        doc["movie"]["output_file"] = unsafe
        result = validate_v3(doc, legacy_project)
        assert not result.valid, unsafe


def test_migration_dry_run_is_read_only(legacy_project):
    legacy_file = legacy_project / "project.json"
    before = legacy_file.read_bytes()
    result = ProjectRepository().migrate(legacy_project)
    assert result.dry_run and not result.written
    assert result.document["schema_version"] == "3.0.0"
    assert not (legacy_project / "project_v3.json").exists()
    assert legacy_file.read_bytes() == before


def test_migration_writes_only_v3_file(legacy_project):
    original = (legacy_project / "project.json").read_bytes()
    manifest = (legacy_project / "output" / "render_manifest.json").read_bytes()
    result = ProjectRepository().migrate(legacy_project, dry_run=False)
    assert result.written
    assert result.target.is_file()
    assert ProjectRepository().load(legacy_project)["schema_version"] == "3.0.0"
    assert (legacy_project / "project.json").read_bytes() == original
    assert (legacy_project / "output" / "render_manifest.json").read_bytes() == manifest


def test_migration_does_not_overwrite_existing_v3(legacy_project):
    repo = ProjectRepository()
    first = repo.migrate(legacy_project, dry_run=False)
    before = first.target.read_bytes()
    second = repo.migrate(legacy_project, dry_run=False)
    assert not second.written
    assert first.target.read_bytes() == before


def test_load_existing_v3_preferred(legacy_project, v3):
    v3["metadata"]["title"] = "V3 title"
    (legacy_project / "project_v3.json").write_text(json.dumps(v3), encoding="utf-8")
    assert ProjectRepository().load(legacy_project)["metadata"]["title"] == "V3 title"


def test_invalid_existing_v3_is_not_silently_replaced(legacy_project):
    target = legacy_project / "project_v3.json"
    target.write_text('{"schema_version":"invalid"}', encoding="utf-8")
    with pytest.raises(ProjectSchemaError, match="Invalid V3"):
        ProjectRepository().load(legacy_project)
    with pytest.raises(ProjectSchemaError, match="Existing V3 file is invalid"):
        ProjectRepository().migrate(legacy_project, dry_run=False)
    assert json.loads(target.read_text())["schema_version"] == "invalid"


def test_legacy_qc_and_movie_files_untouched(legacy_project):
    scene = legacy_project / "scenes" / "scene_001"
    scene.mkdir(parents=True)
    qc = scene / "qc_checklist.json"
    movie = legacy_project / "output" / "movie_complete.mp4"
    qc.write_bytes(b'{"overall_qc":"PASS"}')
    movie.write_bytes(b"existing-movie-bytes")
    before = (qc.read_bytes(), movie.read_bytes())
    ProjectRepository().migrate(legacy_project, dry_run=False)
    assert (qc.read_bytes(), movie.read_bytes()) == before
