"""V3.0-B3: deterministic Scene Planner for AI Video Director.

Consumes core.chapter_planner.ChapterPlan and creates story/scene_index.json.
Does not call AI, render, or modify legacy scenes, QC or render manifests.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from core.chapter_planner import ChapterPlan, load_chapter_plan, validate_chapter_plan

VERSION = "3.0.0"
SCENE_ID = re.compile(r"^scene_[0-9]{3,}$")


class ScenePlanError(ValueError):
    pass


@dataclass(frozen=True)
class PlannedScene:
    scene_id: str
    chapter_id: str
    order: int
    chapter_order: int
    target_duration_seconds: int
    scene_goal: str
    visual_direction: str
    narration_outline: str
    prompt_requirements: list[str]
    scene_file: str


@dataclass(frozen=True)
class SceneIndex:
    schema_version: str
    topic: str
    target_duration_seconds: int
    scene_count: int
    scenes: list[PlannedScene]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _positive_int(value: Any, name: str) -> int:
    if type(value) is not int or value <= 0:
        raise ScenePlanError(f"{name} must be a positive integer")
    return value


def validate_scene_index(data: dict[str, Any]) -> None:
    if not isinstance(data, dict) or data.get("schema_version") != VERSION:
        raise ScenePlanError("Unsupported scene index schema")
    total = _positive_int(
        data.get("target_duration_seconds"), "target_duration_seconds"
    )
    count = _positive_int(data.get("scene_count"), "scene_count")
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or len(scenes) != count:
        raise ScenePlanError("Scene count mismatch")
    duration_sum = 0
    last_chapter_order = 0
    seen_ids = set()
    for position, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            raise ScenePlanError("Scene must be an object")
        expected = f"scene_{position:03d}"
        if scene.get("scene_id") != expected or scene.get("order") != position:
            raise ScenePlanError("Scene IDs/order must be globally sequential")
        if expected in seen_ids:
            raise ScenePlanError("Duplicate scene ID")
        seen_ids.add(expected)
        chapter_order = _positive_int(scene.get("chapter_order"), "chapter_order")
        if chapter_order < last_chapter_order or chapter_order > last_chapter_order + 1:
            raise ScenePlanError("Chapter order is not contiguous")
        if scene.get("chapter_id") != f"chapter_{chapter_order:03d}":
            raise ScenePlanError("Chapter reference mismatch")
        last_chapter_order = chapter_order
        duration_sum += _positive_int(
            scene.get("target_duration_seconds"), "scene duration"
        )
        for name in ("scene_goal", "visual_direction", "narration_outline"):
            value = scene.get(name)
            if not isinstance(value, str) or not value.strip():
                raise ScenePlanError(f"Missing {name}")
        requirements = scene.get("prompt_requirements")
        if (
            not isinstance(requirements, list)
            or not requirements
            or any(
                not isinstance(item, str) or not item.strip() for item in requirements
            )
        ):
            raise ScenePlanError("Invalid prompt requirements")
        if scene.get("scene_file") != f"scenes/{expected}/scene.json":
            raise ScenePlanError("Unsafe or incorrect scene_file")
    if duration_sum != total:
        raise ScenePlanError("Scene durations do not equal target duration")


def plan_scenes(chapters: ChapterPlan) -> SceneIndex:
    """Allocate each chapter's exact duration across its planned scenes.

    For each chapter, distribute remainder seconds to earliest scenes.
    This preserves chapter boundaries and global scene ordering.
    """
    validate_chapter_plan(chapters.to_dict())
    scenes: list[PlannedScene] = []
    for chapter in chapters.chapters:
        count = chapter.planned_scene_count
        if chapter.target_duration_seconds < count:
            raise ScenePlanError("Chapter has more scenes than whole seconds")
        base, extra = divmod(chapter.target_duration_seconds, count)
        for offset, scene_id in enumerate(chapter.scene_ids):
            if not SCENE_ID.fullmatch(scene_id):
                raise ScenePlanError(f"Invalid scene ID: {scene_id}")
            order = len(scenes) + 1
            scenes.append(
                PlannedScene(
                    scene_id=scene_id,
                    chapter_id=chapter.chapter_id,
                    order=order,
                    chapter_order=chapter.order,
                    target_duration_seconds=base + (offset < extra),
                    scene_goal=f"Develop {chapter.objective} (beat {offset + 1}/{count}).",
                    visual_direction=f"{chapter.narrative_role} visual beat {offset + 1}: establish subject and continuity.",
                    narration_outline=f"Explain the key point of {chapter.title}, beat {offset + 1}.",
                    prompt_requirements=[
                        "consistent visual style",
                        "subject continuity",
                        "no embedded subtitles",
                    ],
                    scene_file=f"scenes/{scene_id}/scene.json",
                )
            )
    result = SceneIndex(
        VERSION, chapters.topic, chapters.target_duration_seconds, len(scenes), scenes
    )
    validate_scene_index(result.to_dict())
    return result


def plan_from_project(project: str | Path) -> SceneIndex:
    return plan_scenes(load_chapter_plan(project))


def save_scene_index(
    project: str | Path, index: SceneIndex, *, overwrite: bool = False
) -> Path:
    root = Path(project).resolve()
    if not (root / "project.json").is_file():
        raise ScenePlanError("Project must contain project.json")
    validate_scene_index(index.to_dict())
    story = root / "story"
    if story.is_symlink():
        raise ScenePlanError("Symlinked story directory is not allowed")
    story.mkdir(exist_ok=True)
    target = story / "scene_index.json"
    if target.is_symlink():
        raise ScenePlanError("Symlinked scene index is not allowed")
    if target.exists() and not overwrite:
        raise ScenePlanError("scene_index.json already exists")
    fd, temp = tempfile.mkstemp(prefix=".scene_index_", suffix=".tmp", dir=story)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(index.to_dict(), stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if target.exists() and not overwrite:
            raise ScenePlanError("scene_index.json already exists")
        os.replace(temp, target)
    finally:
        Path(temp).unlink(missing_ok=True)
    return target


def load_scene_index(project: str | Path) -> SceneIndex:
    data = json.loads(
        (Path(project) / "story" / "scene_index.json").read_text(encoding="utf-8")
    )
    validate_scene_index(data)
    return SceneIndex(
        schema_version=data["schema_version"],
        topic=data["topic"],
        target_duration_seconds=data["target_duration_seconds"],
        scene_count=data["scene_count"],
        scenes=[PlannedScene(**item) for item in data["scenes"]],
    )
