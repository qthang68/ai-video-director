"""V3.0-B5 read-only cross-layer planning validation gate.

Validates story outline, chapter plan, scene index, narration plan together.
No AI, TTS, rendering, file writes, or changes to legacy project data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from core.chapter_planner import ChapterPlan, load_chapter_plan, validate_chapter_plan
from core.narration_planner import (
    NarrationPlan,
    load_narration_plan,
    validate_narration_plan,
)
from core.scene_planner import SceneIndex, load_scene_index, validate_scene_index
from core.story_outline import StoryOutline, load_outline, validate_outline


@dataclass
class PlanningReport:
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "VALID" if self.valid else "INVALID"

    @property
    def ready_for_render(self) -> bool:
        return self.valid


def validate_planning(
    outline: StoryOutline,
    chapters: ChapterPlan,
    scenes: SceneIndex,
    narration: NarrationPlan,
) -> PlanningReport:
    """Validate each layer, then verify IDs, durations and references across layers."""
    errors: list[str] = []
    warnings: list[str] = []
    for name, obj, validator in (
        ("outline", outline, validate_outline),
        ("chapters", chapters, validate_chapter_plan),
        ("scenes", scenes, validate_scene_index),
        ("narration", narration, validate_narration_plan),
    ):
        try:
            validator(obj.to_dict())
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            errors.append(f"{name}: {exc}")
    if errors:
        return PlanningReport(False, errors, warnings)

    expected_duration = outline.target_duration_seconds
    for name, obj in (
        ("chapters", chapters),
        ("scenes", scenes),
        ("narration", narration),
    ):
        if obj.target_duration_seconds != expected_duration:
            errors.append(f"{name}: target duration differs from outline")
        if obj.topic != outline.topic:
            errors.append(f"{name}: topic differs from outline")
    if len(chapters.chapters) != len(outline.chapters):
        errors.append("chapters: chapter count differs from outline")
    for expected, actual in zip(outline.chapters, chapters.chapters):
        if (
            expected.chapter_id != actual.chapter_id
            or expected.order != actual.order
            or expected.target_duration_seconds != actual.target_duration_seconds
        ):
            errors.append(f"chapters/{actual.chapter_id}: outline chapter mismatch")

    by_id = {s.scene_id: s for s in scenes.scenes}
    chapter_scene_ids = [
        sid for chapter in chapters.chapters for sid in chapter.scene_ids
    ]
    if chapter_scene_ids != [s.scene_id for s in scenes.scenes]:
        errors.append("scenes: scene ordering differs from chapter plan")
    for chapter in chapters.chapters:
        related = [by_id[sid] for sid in chapter.scene_ids if sid in by_id]
        if len(related) != len(chapter.scene_ids):
            errors.append(f"scenes/{chapter.chapter_id}: missing scene")
        if (
            sum(s.target_duration_seconds for s in related)
            != chapter.target_duration_seconds
        ):
            errors.append(f"scenes/{chapter.chapter_id}: duration mismatch")
        for scene in related:
            if (
                scene.chapter_id != chapter.chapter_id
                or scene.chapter_order != chapter.order
            ):
                errors.append(f"scenes/{scene.scene_id}: wrong chapter reference")

    if len(narration.scenes) != len(scenes.scenes):
        errors.append("narration: scene count mismatch")
    for scene, beat in zip(scenes.scenes, narration.scenes):
        if beat.scene_id != scene.scene_id or beat.order != scene.order:
            errors.append(f"narration/{scene.scene_id}: scene order mismatch")
        if beat.chapter_id != scene.chapter_id:
            errors.append(f"narration/{scene.scene_id}: chapter mismatch")
        if beat.scene_duration_seconds != scene.target_duration_seconds:
            errors.append(f"narration/{scene.scene_id}: duration mismatch")
        if beat.narration_outline != scene.narration_outline:
            errors.append(f"narration/{scene.scene_id}: outline differs from scene")
        if beat.requires_script_review:
            warnings.append(f"narration/{scene.scene_id}: script requires review")
    return PlanningReport(not errors, errors, warnings)


def validate_project_planning(project: str | Path) -> PlanningReport:
    """Read the four project manifests only. Missing files yield INVALID."""
    root = Path(project)
    try:
        return validate_planning(
            load_outline(root),
            load_chapter_plan(root),
            load_scene_index(root),
            load_narration_plan(root),
        )
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return PlanningReport(False, [f"project planning files: {exc}"])
