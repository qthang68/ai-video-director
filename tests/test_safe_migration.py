"""Isolated V3 safe migration tests; all mutations occur in tmp_path."""
import json
from pathlib import Path

import pytest
from core.safe_migration import SafeMigrationService, ProjectSchemaError, sha256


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


def test_dry_run_does_not_write(project):
    result = SafeMigrationService().migrate(project)
    assert result.dry_run and not result.written
    assert not (project / "project_v3.json").exists()
    assert not (project / "backups").exists()


def test_migration_creates_verified_snapshots(project):
    result = SafeMigrationService().migrate(project, dry_run=False)
    assert result.written and result.target.is_file()
    journal = json.loads(result.journal.read_text(encoding="utf-8"))
    assert journal["state"] == "COMMITTED"
    assert journal["target_sha256"] == sha256(result.target)
    for relative, digest in journal["source_sha256"].items():
        assert sha256(project / relative) == digest
        assert sha256(result.journal.parent / relative) == digest


def test_rollback_dry_run_preserves_v3(project):
    service = SafeMigrationService()
    result = service.migrate(project, dry_run=False)
    preview = service.rollback(project, result.migration_id)
    assert preview.dry_run and not preview.written
    assert result.target.exists()


def test_rollback_removes_only_v3(project):
    service = SafeMigrationService()
    before = (project / "project.json").read_bytes()
    result = service.migrate(project, dry_run=False)
    service.rollback(project, result.migration_id, dry_run=False)
    assert not result.target.exists()
    assert (project / "project.json").read_bytes() == before
    assert json.loads(result.journal.read_text())["state"] == "ROLLED_BACK"


def test_rollback_refuses_modified_v3(project):
    service = SafeMigrationService()
    result = service.migrate(project, dry_run=False)
    result.target.write_text('{"custom":true}', encoding="utf-8")
    with pytest.raises(ProjectSchemaError, match="modified"):
        service.rollback(project, result.migration_id, dry_run=False)
    assert result.target.exists()


def test_rollback_refuses_changed_legacy(project):
    service = SafeMigrationService()
    result = service.migrate(project, dry_run=False)
    (project / "project.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ProjectSchemaError, match="Legacy source changed"):
        service.rollback(project, result.migration_id, dry_run=False)
    assert result.target.exists()


def test_migration_never_overwrites_v3(project):
    service = SafeMigrationService()
    service.migrate(project, dry_run=False)
    with pytest.raises(ProjectSchemaError, match="already exists"):
        service.migrate(project, dry_run=False)


def test_inspect_journal(project):
    service = SafeMigrationService()
    result = service.migrate(project, dry_run=False)
    records = service.inspect(project)
    assert any(r["migration_id"] == result.migration_id and r["state"] == "COMMITTED" for r in records)
