"""AI Video Director V3: backward-compatible project metadata layer.

Install as core/project_schema.py; keep schemas/project_v3.schema.json.
Default operations are read-only. Migration writes only project_v3.json,
never modifies project.json, render_manifest.json, or QC artifacts.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "3.0.0"
PROJECT_V3_FILE = "project_v3.json"
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


class ProjectSchemaError(ValueError):
    """Invalid project metadata, schema, or unsafe path."""


@dataclass
class ValidationReport:
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class MigrationResult:
    project_path: Path
    target: Path
    dry_run: bool
    document: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    written: bool = False
    backup: Path | None = None


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProjectSchemaError(f"Cannot read JSON {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ProjectSchemaError(f"Expected JSON object in {path}")
    return data


def _safe_relative_path(value: str, project: Path) -> Path:
    """Reject traversal, absolute paths, Windows drives and symlink escapes."""
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        raise ProjectSchemaError(f"Invalid relative path: {value!r}")
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        raise ProjectSchemaError(f"Absolute path prohibited: {value!r}")
    if any(part in ("", ".", "..") for part in value.split("/")):
        raise ProjectSchemaError(f"Unsafe path segment: {value!r}")
    root = project.resolve()
    resolved = (root / value).resolve()
    if not resolved.is_relative_to(root):
        raise ProjectSchemaError(f"Path escapes project: {value!r}")
    return resolved


def schema_path() -> Path:
    # Installed as core/project_schema.py, schema resides in sibling schemas/.
    return Path(__file__).resolve().parent.parent / "schemas" / "project_v3.schema.json"


def validate_v3(
    document: dict[str, Any],
    project_path: str | Path | None = None,
    schema_file: str | Path | None = None,
) -> ValidationReport:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        from jsonschema import Draft202012Validator, FormatChecker
    except ImportError as exc:
        raise ProjectSchemaError(
            "Install jsonschema: python -m pip install jsonschema"
        ) from exc
    schema = _read_json(Path(schema_file) if schema_file else schema_path())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors.extend(
        f"{'/'.join(map(str, e.absolute_path)) or '$'}: {e.message}"
        for e in sorted(
            validator.iter_errors(document), key=lambda e: str(e.absolute_path)
        )
    )
    if project_path is not None:
        root = Path(project_path)
        for section, keys in {
            "story": ("outline_file", "chapters_file"),
            "scenes": ("source", "scene_index_file"),
            "render": ("manifest_file",),
            "movie": ("manifest_file", "output_file"),
        }.items():
            section_data = document.get(section, {})
            if not isinstance(section_data, dict):
                continue
            for key in keys:
                value = section_data.get(key)
                if isinstance(value, str):
                    try:
                        _safe_relative_path(value, root)
                    except ProjectSchemaError as exc:
                        errors.append(f"{section}/{key}: {exc}")
        if document.get("project_id") != root.name:
            warnings.append("project_id differs from directory name")
    return ValidationReport(valid=not errors, errors=errors, warnings=warnings)


def _resolution(value: Any) -> str:
    mapping = {"720p": "1280x720", "1080p": "1920x1080", "4k": "3840x2160"}
    text = str(value or "720p").lower()
    return mapping.get(
        text,
        text if re.fullmatch(r"[1-9][0-9]{1,4}x[1-9][0-9]{1,4}", text) else "1280x720",
    )


def legacy_to_v3(project_path: str | Path) -> tuple[dict[str, Any], list[str]]:
    """Convert V2 metadata in memory. No files are written."""
    project = Path(project_path)
    legacy = _read_json(project / "project.json")
    manifest_path = project / "output" / "render_manifest.json"
    manifest = _read_json(manifest_path) if manifest_path.exists() else {}
    project_id = project.name
    if not ID_RE.fullmatch(project_id):
        raise ProjectSchemaError(f"Invalid project directory name: {project_id!r}")
    warnings: list[str] = []
    scenes = manifest.get("scenes", {})
    if isinstance(scenes, dict) and scenes and legacy.get("scene_count") != len(scenes):
        warnings.append(
            f"Legacy scene_count={legacy.get('scene_count')!r}; "
            f"render manifest has {len(scenes)} scenes. Neither file was changed."
        )
    raw_duration = legacy.get("duration_seconds", 10)
    try:
        duration = float(raw_duration)
    except (TypeError, ValueError) as exc:
        raise ProjectSchemaError(f"Invalid legacy duration: {raw_duration!r}") from exc
    if duration <= 0:
        raise ProjectSchemaError("Legacy duration_seconds must be positive")
    created = legacy.get("created_at")
    if not isinstance(created, str) or not created:
        # Stable value for missing metadata; do not pretend it is the original creation time.
        created = datetime.fromtimestamp(
            (project / "project.json").stat().st_mtime, tz=UTC
        ).isoformat()
        warnings.append("created_at missing; used project.json modification time")
    document = {
        "schema_version": SCHEMA_VERSION,
        "project_id": project_id,
        "metadata": {
            "title": str(legacy.get("title") or legacy.get("name") or project_id),
            "topic": str(legacy.get("topic") or legacy.get("title") or project_id),
            "description": str(legacy.get("description") or ""),
            "language": str(legacy.get("language") or "en"),
            "created_at": created,
        },
        "production": {
            "target_duration_seconds": duration,
            "resolution": _resolution(legacy.get("resolution")),
            "fps": 30,
            "aspect_ratio": "16:9",
            "scene_target_seconds": 10,
        },
        "story": {
            "outline_file": "story/outline.json",
            "chapters_file": "story/chapters.json",
        },
        "scenes": {
            "source": "output/render_manifest.json",
            "ordering": "explicit",
            "scene_index_file": "story/scene_index.json",
        },
        "render": {
            "engine": str(legacy.get("render_engine") or "unknown"),
            "manifest_file": "output/render_manifest.json",
            "max_concurrent_jobs": 2,
            "retry_limit": 3,
        },
        "quality": {"approval_required": True, "allow_unapproved_merge": False},
        "movie": {
            "manifest_file": "output/movie_manifest_v3.json",
            "output_file": "output/movie_complete.mp4",
        },
        "lifecycle": {"status": "ACTIVE", "archived": False},
    }
    report = validate_v3(document, project)
    if not report.valid:
        raise ProjectSchemaError(
            "Generated V3 metadata invalid: " + "; ".join(report.errors)
        )
    return document, warnings + report.warnings


class ProjectRepository:
    def load(self, project_path: str | Path) -> dict[str, Any]:
        project = Path(project_path)
        v3 = project / PROJECT_V3_FILE
        if v3.is_file():
            document = _read_json(v3)
            report = validate_v3(document, project)
            if not report.valid:
                raise ProjectSchemaError(
                    "Invalid V3 project: " + "; ".join(report.errors)
                )
            return document
        document, _ = legacy_to_v3(project)
        return document

    def validate(self, project_path: str | Path) -> ValidationReport:
        project = Path(project_path)
        if (project / PROJECT_V3_FILE).is_file():
            return validate_v3(_read_json(project / PROJECT_V3_FILE), project)
        _, warnings = legacy_to_v3(project)
        return ValidationReport(True, warnings=warnings)

    def migrate(
        self, project_path: str | Path, dry_run: bool = True
    ) -> MigrationResult:
        project = Path(project_path)
        target = project / PROJECT_V3_FILE
        if target.exists():
            # Never overwrite an existing V3 file silently.
            document = _read_json(target)
            report = validate_v3(document, project)
            if not report.valid:
                raise ProjectSchemaError(
                    "Existing V3 file is invalid: " + "; ".join(report.errors)
                )
            return MigrationResult(
                project,
                target,
                dry_run,
                document,
                ["V3 file already exists; no changes made"],
            )
        document, warnings = legacy_to_v3(project)
        result = MigrationResult(project, target, dry_run, document, warnings)
        if dry_run:
            return result
        # Atomic create: do not overwrite concurrent writes. The original
        # project.json remains untouched, so no legacy backup is necessary.
        fd, temp_name = tempfile.mkstemp(
            prefix=".project_v3_", suffix=".tmp", dir=project
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(document, file, indent=2, ensure_ascii=False)
                file.write("\n")
                file.flush()
                os.fsync(file.fileno())
            if target.exists():
                raise ProjectSchemaError(
                    f"V3 target appeared during migration: {target}"
                )
            # Atomic exclusive creation avoids replacing another process's V3.
            with open(temp_name, "rb") as source, open(target, "xb") as dest:
                shutil.copyfileobj(source, dest)
                dest.flush()
                os.fsync(dest.fileno())
            result.written = True
        finally:
            Path(temp_name).unlink(missing_ok=True)
        return result
