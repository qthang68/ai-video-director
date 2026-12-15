"""AI Video Director V3.0-B1: deterministic, provider-independent story outlines.

Install as core/story_outline.py. No network or AI calls. Output is a
structured planning draft for subsequent chapter/scene planners, not a claim
of AI-generated narrative quality. Writes only when save_outline is called.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "3.0.0"
MAX_CHAPTERS = 100


class OutlineError(ValueError):
    pass


@dataclass(frozen=True)
class OutlineRequest:
    topic: str
    target_duration_seconds: int
    language: str = "English"
    style: str = "documentary"
    audience: str = "general"
    chapter_target_seconds: int = 240


@dataclass(frozen=True)
class ChapterOutline:
    chapter_id: str
    order: int
    title: str
    objective: str
    target_duration_seconds: int
    narrative_role: str


@dataclass(frozen=True)
class StoryOutline:
    schema_version: str
    topic: str
    language: str
    style: str
    audience: str
    target_duration_seconds: int
    chapters: list[ChapterOutline]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _clean(value: str, label: str, limit: int = 300) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OutlineError(f"{label} must be a nonempty string")
    value = " ".join(value.split())
    if len(value) > limit:
        raise OutlineError(f"{label} exceeds {limit} characters")
    return value


def validate_outline(document: dict[str, Any]) -> None:
    if not isinstance(document, dict) or document.get("schema_version") != SCHEMA_VERSION:
        raise OutlineError("Invalid outline schema version")
    duration = document.get("target_duration_seconds")
    if type(duration) is not int or duration < 1 or duration > 86400:
        raise OutlineError("Invalid target duration")
    chapters = document.get("chapters")
    if not isinstance(chapters, list) or not 1 <= len(chapters) <= MAX_CHAPTERS:
        raise OutlineError("Invalid chapter list")
    total = 0
    for i, chapter in enumerate(chapters, 1):
        if not isinstance(chapter, dict):
            raise OutlineError("Chapter must be an object")
        if chapter.get("chapter_id") != f"chapter_{i:03d}" or chapter.get("order") != i:
            raise OutlineError("Chapter IDs/order must be unique and sequential")
        for key in ("title", "objective", "narrative_role"):
            _clean(chapter.get(key), key, 1000)
        seconds = chapter.get("target_duration_seconds")
        if type(seconds) is not int or seconds <= 0:
            raise OutlineError("Invalid chapter duration")
        total += seconds
    if total != duration:
        raise OutlineError(f"Chapter durations {total} do not equal target {duration}")


def create_outline(request: OutlineRequest) -> StoryOutline:
    topic = _clean(request.topic, "topic")
    language = _clean(request.language, "language", 35)
    style = _clean(request.style, "style", 100)
    audience = _clean(request.audience, "audience", 100)
    duration = request.target_duration_seconds
    chapter_target = request.chapter_target_seconds
    if type(duration) is not int or not 1 <= duration <= 86400:
        raise OutlineError("target_duration_seconds must be 1..86400")
    if type(chapter_target) is not int or chapter_target < 1:
        raise OutlineError("chapter_target_seconds must be positive")
    # Ceil division with a cap: prevents empty chapters for very short videos.
    count = min(duration, (duration + chapter_target - 1) // chapter_target)
    if count > MAX_CHAPTERS:
        raise OutlineError(f"Outline exceeds {MAX_CHAPTERS} chapters; increase chapter_target_seconds")
    base, remainder = divmod(duration, count)
    roles = ("Introduction", "Context", "Development", "Analysis", "Conclusion")
    chapters = []
    for index in range(count):
        role = roles[min(4, index * len(roles) // count)]
        if index == count - 1:
            role = "Conclusion" if count > 1 else "Overview"
        chapters.append(ChapterOutline(
            chapter_id=f"chapter_{index + 1:03d}", order=index + 1,
            title=f"{topic}: {role} {index + 1}",
            objective=f"Plan the {role.lower()} of {topic} for a {audience} audience.",
            target_duration_seconds=base + (1 if index < remainder else 0),
            narrative_role=role,
        ))
    result = StoryOutline(SCHEMA_VERSION, topic, language, style, audience, duration, chapters)
    validate_outline(result.to_dict())
    return result


def save_outline(project: str | Path, outline: StoryOutline, *, overwrite: bool = False) -> Path:
    """Explicit write to story/outline.json; no other project file is changed."""
    project = Path(project).resolve()
    if not project.is_dir() or not (project / "project.json").is_file():
        raise OutlineError("Project directory must contain project.json")
    document = outline.to_dict()
    validate_outline(document)
    story = project / "story"
    if story.is_symlink():
        raise OutlineError("Symlinked story directory is not allowed")
    story.mkdir(exist_ok=True)
    target = story / "outline.json"
    if target.is_symlink():
        raise OutlineError("Symlinked outline file is not allowed")
    if target.exists() and not overwrite:
        raise OutlineError("Outline already exists; overwrite=False")
    payload = (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    fd, name = tempfile.mkstemp(prefix=".outline_", suffix=".tmp", dir=story)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        if target.exists() and not overwrite:
            raise OutlineError("Outline already exists; overwrite=False")
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)
    return target


def load_outline(project: str | Path) -> StoryOutline:
    target = Path(project) / "story" / "outline.json"
    document = json.loads(target.read_text(encoding="utf-8"))
    validate_outline(document)
    return StoryOutline(
        schema_version=document["schema_version"], topic=document["topic"],
        language=document["language"], style=document["style"],
        audience=document["audience"], target_duration_seconds=document["target_duration_seconds"],
        chapters=[ChapterOutline(**chapter) for chapter in document["chapters"]],
    )
