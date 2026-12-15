"""V3.0-A4 safe project migration and rollback.

Install at core/safe_migration.py alongside core/project_schema.py.
Default migrate() is dry-run. Only project_v3.json is created/removed;
legacy metadata, render manifests, QC and MP4 files are never modified.

A journal and immutable snapshots are stored in backups/v3_migrations/.
Rollback refuses to remove a V3 file whose hash changed after migration.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .project_schema import (
    ProjectSchemaError,
    legacy_to_v3,
    validate_v3,
)

TARGET = "project_v3.json"
SNAPSHOTS = ("project.json", "output/render_manifest.json")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".migration_", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def _read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ProjectSchemaError(f"Invalid migration journal: {path}")
    return data


def _root(project: str | Path) -> Path:
    root = Path(project).resolve()
    if not root.is_dir() or not (root / "project.json").is_file():
        raise ProjectSchemaError(f"Legacy project missing: {root}")
    return root


def _snapshot_dir(root: Path) -> Path:
    return root / "backups" / "v3_migrations"


def _journal_path(root: Path, migration_id: str) -> Path:
    if not migration_id or not all(c.isalnum() or c in "-_" for c in migration_id):
        raise ProjectSchemaError("Invalid migration ID")
    return _snapshot_dir(root) / migration_id / "journal.json"


@dataclass
class MigrationOutcome:
    migration_id: str | None
    dry_run: bool
    written: bool
    target: Path
    warnings: list[str]
    journal: Path | None = None


class SafeMigrationService:
    def migrate(self, project: str | Path, dry_run: bool = True) -> MigrationOutcome:
        root = _root(project)
        target = root / TARGET
        if target.exists():
            raise ProjectSchemaError(
                "project_v3.json already exists; refusing to overwrite"
            )
        document, warnings = legacy_to_v3(root)
        report = validate_v3(document, root)
        if not report.valid:
            raise ProjectSchemaError(
                "V3 validation failed: " + "; ".join(report.errors)
            )
        if dry_run:
            return MigrationOutcome(None, True, False, target, warnings)

        migration_id = (
            datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "_" + uuid.uuid4().hex[:12]
        )
        journal_path = _journal_path(root, migration_id)
        directory = journal_path.parent
        directory.mkdir(parents=True, exist_ok=False)
        source_hashes: dict[str, str] = {}
        for relative in SNAPSHOTS:
            source = root / relative
            if source.is_file():
                snapshot = directory / relative
                snapshot.parent.mkdir(parents=True, exist_ok=True)
                # Copy original bytes and verify integrity before committing.
                snapshot.write_bytes(source.read_bytes())
                if sha256(snapshot) != sha256(source):
                    raise ProjectSchemaError(f"Backup hash mismatch: {relative}")
                source_hashes[relative] = sha256(source)
        journal = {
            "migration_id": migration_id,
            "state": "PREPARED",
            "created_at": datetime.now(UTC).isoformat(),
            "target": TARGET,
            "source_sha256": source_hashes,
            "target_sha256": None,
        }
        _atomic_json(journal_path, journal)
        # A legacy file modified during backup is a conflict, not a migration input.
        for relative, digest in source_hashes.items():
            if sha256(root / relative) != digest:
                raise ProjectSchemaError(f"Source changed during migration: {relative}")
        if target.exists():
            raise ProjectSchemaError("V3 target appeared during migration")
        # Exclusive create prevents overwriting a concurrently created target.
        payload = (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode(
            "utf-8"
        )
        try:
            with target.open("xb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
        except FileExistsError as exc:
            raise ProjectSchemaError("Concurrent V3 migration detected") from exc
        journal["target_sha256"] = sha256(target)
        journal["state"] = "COMMITTED"
        _atomic_json(journal_path, journal)
        return MigrationOutcome(
            migration_id, False, True, target, warnings, journal_path
        )

    def rollback(
        self, project: str | Path, migration_id: str, dry_run: bool = True
    ) -> MigrationOutcome:
        root = _root(project)
        journal_path = _journal_path(root, migration_id)
        journal = _read_json(journal_path)
        if (
            journal.get("migration_id") != migration_id
            or journal.get("target") != TARGET
        ):
            raise ProjectSchemaError("Journal identity mismatch")
        if journal.get("state") != "COMMITTED":
            raise ProjectSchemaError("Only committed migrations can be rolled back")
        target = root / TARGET
        expected = journal.get("target_sha256")
        if not target.is_file() or not expected or sha256(target) != expected:
            raise ProjectSchemaError(
                "V3 file missing or modified; refusing destructive rollback"
            )
        for relative, digest in journal.get("source_sha256", {}).items():
            snapshot = journal_path.parent / relative
            if not snapshot.is_file() or sha256(snapshot) != digest:
                raise ProjectSchemaError(f"Backup integrity failure: {relative}")
            source = root / relative
            if not source.is_file() or sha256(source) != digest:
                raise ProjectSchemaError(f"Legacy source changed: {relative}")
        if dry_run:
            return MigrationOutcome(migration_id, True, False, target, [], journal_path)
        target.unlink()
        journal["state"] = "ROLLED_BACK"
        journal["rolled_back_at"] = datetime.now(UTC).isoformat()
        _atomic_json(journal_path, journal)
        return MigrationOutcome(migration_id, False, True, target, [], journal_path)

    def inspect(self, project: str | Path) -> list[dict]:
        """Report journal state, including interrupted PREPARED transactions."""
        root = _root(project)
        base = _snapshot_dir(root)
        if not base.exists():
            return []
        results = []
        for journal_file in sorted(base.glob("*/journal.json")):
            journal = _read_json(journal_file)
            results.append(
                {
                    "migration_id": journal.get("migration_id"),
                    "state": journal.get("state"),
                    "journal": str(journal_file),
                }
            )
        return results
