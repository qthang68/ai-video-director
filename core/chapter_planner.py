"""V3.0-B2 Chapter Planner, compatible with core.story_outline V3.

Creates story/chapters.json from story/outline.json without generating video,
calling an AI API, or modifying the source outline. Saving is explicit.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from core.story_outline import StoryOutline, load_outline, validate_outline

VERSION = "3.0.0"


class ChapterPlanError(ValueError):
    """Invalid chapter planning data or unsafe persistence operation."""


@dataclass(frozen=True)
class PlannedChapter:
    chapter_id: str
    title: str
    order: int
    objective: str
    narrative_role: str
    target_duration_seconds: int
    planned_scene_count: int
    scene_ids: list[str]


@dataclass(frozen=True)
class ChapterPlan:
    schema_version: str
    topic: str
    target_duration_seconds: int
    scene_target_seconds: int
    planned_scene_count: int
    chapters: list[PlannedChapter]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _positive_int(value: object, label: str) -> int:
    if type(value) is not int or value <= 0:
        raise ChapterPlanError(f"{label} must be a positive integer")
    return value


def validate_chapter_plan(data: dict[str, Any]) -> None:
    if not isinstance(data, dict) or data.get("schema_version") != VERSION:
        raise ChapterPlanError("Unsupported chapter plan version")
    target = _positive_int(data.get("target_duration_seconds"), "target_duration_seconds")
    _positive_int(data.get("scene_target_seconds"), "scene_target_seconds")
    chapters = data.get("chapters")
    if not isinstance(chapters, list) or not chapters:
        raise ChapterPlanError("chapters must be a nonempty list")
    total_duration = 0
    total_scenes = 0
    ids = []
    for index, chapter in enumerate(chapters, 1):
        if not isinstance(chapter, dict):
            raise ChapterPlanError("chapter must be an object")
        if chapter.get("chapter_id") != f"chapter_{index:03d}" or chapter.get("order") != index:
            raise ChapterPlanError("Chapter IDs and order must be sequential")
        for field in ("title", "objective", "narrative_role"):
            if not isinstance(chapter.get(field), str) or not chapter[field].strip():
                raise ChapterPlanError(f"Missing chapter {field}")
        total_duration += _positive_int(chapter.get("target_duration_seconds"), "chapter duration")
        count = _positive_int(chapter.get("planned_scene_count"), "planned_scene_count")
        scene_ids = chapter.get("scene_ids")
        if not isinstance(scene_ids, list) or len(scene_ids) != count:
            raise ChapterPlanError("scene_ids count does not match planned_scene_count")
        if any(not isinstance(scene, str) or not scene.startswith("scene_") for scene in scene_ids):
            raise ChapterPlanError("Invalid scene ID")
        ids.extend(scene_ids)
        total_scenes += count
    if total_duration != target:
        raise ChapterPlanError("Chapter durations do not equal target duration")
    if total_scenes != data.get("planned_scene_count"):
        raise ChapterPlanError("Total planned scene count mismatch")
    if len(set(ids)) != len(ids):
        raise ChapterPlanError("Duplicate scene IDs")
    if ids != [f"scene_{i:03d}" for i in range(1, len(ids) + 1)]:
        raise ChapterPlanError("Scene IDs must be globally sequential")


def plan_chapters(outline: StoryOutline, scene_target_seconds: int = 10) -> ChapterPlan:
    """Plan scenes using ceil(duration/scene_target) for each chapter.

    Scene IDs are globally sequential, not restarted for each chapter.
    Durations remain exact at chapter level; B3 will allocate per-scene time.
    """
    _positive_int(scene_target_seconds, "scene_target_seconds")
    validate_outline(outline.to_dict())
    chapters = []
    next_scene = 1
    for item in outline.chapters:
        count = (item.target_duration_seconds + scene_target_seconds - 1) // scene_target_seconds
        scene_ids = [f"scene_{i:03d}" for i in range(next_scene, next_scene + count)]
        next_scene += count
        chapters.append(PlannedChapter(
            chapter_id=item.chapter_id,
            title=item.title,
            order=item.order,
            objective=item.objective,
            narrative_role=item.narrative_role,
            target_duration_seconds=item.target_duration_seconds,
            planned_scene_count=count,
            scene_ids=scene_ids,
        ))
    result = ChapterPlan(VERSION, outline.topic, outline.target_duration_seconds,
                         scene_target_seconds, next_scene - 1, chapters)
    validate_chapter_plan(result.to_dict())
    return result


def plan_from_project(project: str | Path, scene_target_seconds: int = 10) -> ChapterPlan:
    return plan_chapters(load_outline(project), scene_target_seconds)


def save_chapter_plan(project: str | Path, plan: ChapterPlan, *, overwrite: bool = False) -> Path:
    """Explicitly write only story/chapters.json; refuse overwrite by default."""
    root = Path(project).resolve()
    if not (root / "project.json").is_file():
        raise ChapterPlanError("Project must contain project.json")
    validate_chapter_plan(plan.to_dict())
    story = root / "story"
    if story.is_symlink():
        raise ChapterPlanError("Symlinked story directory is not allowed")
    story.mkdir(exist_ok=True)
    target = story / "chapters.json"
    if target.is_symlink():
        raise ChapterPlanError("Symlinked chapters file is not allowed")
    if target.exists() and not overwrite:
        raise ChapterPlanError("chapters.json already exists")
    fd, temp = tempfile.mkstemp(prefix=".chapters_", suffix=".tmp", dir=story)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(plan.to_dict(), stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if target.exists() and not overwrite:
            raise ChapterPlanError("chapters.json already exists")
        os.replace(temp, target)
    finally:
        Path(temp).unlink(missing_ok=True)
    return target


def load_chapter_plan(project: str | Path) -> ChapterPlan:
    path = Path(project) / "story" / "chapters.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    validate_chapter_plan(data)
    return ChapterPlan(
        schema_version=data["schema_version"], topic=data["topic"],
        target_duration_seconds=data["target_duration_seconds"],
        scene_target_seconds=data["scene_target_seconds"],
        planned_scene_count=data["planned_scene_count"],
        chapters=[PlannedChapter(**c) for c in data["chapters"]],
    )
