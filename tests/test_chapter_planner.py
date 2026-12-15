"""V3.0-B2 chapter planner regression tests. Writes only to tmp_path."""

import pytest

from core.chapter_planner import (
    ChapterPlanError,
    load_chapter_plan,
    plan_chapters,
    plan_from_project,
    save_chapter_plan,
    validate_chapter_plan,
)
from core.story_outline import OutlineRequest, create_outline, save_outline


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "demo_project"
    root.mkdir()
    (root / "project.json").write_text('{"name":"demo_project"}', encoding="utf-8")
    save_outline(root, create_outline(OutlineRequest("Future Earth", 1200)))
    return root


def test_20_minute_plan_has_120_scenes():
    plan = plan_chapters(create_outline(OutlineRequest("Future Earth", 1200)))
    assert len(plan.chapters) == 5
    assert plan.planned_scene_count == 120
    assert [c.planned_scene_count for c in plan.chapters] == [24] * 5


def test_scene_ids_are_globally_sequential():
    plan = plan_chapters(create_outline(OutlineRequest("AI", 1200)))
    ids = [scene for chapter in plan.chapters for scene in chapter.scene_ids]
    assert ids == [f"scene_{i:03d}" for i in range(1, 121)]


def test_non_divisible_chapters_round_up():
    plan = plan_chapters(create_outline(OutlineRequest("AI", 101)), 10)
    assert plan.planned_scene_count == 11
    assert sum(c.target_duration_seconds for c in plan.chapters) == 101


def test_short_video_one_scene():
    plan = plan_chapters(create_outline(OutlineRequest("AI", 1)))
    assert plan.planned_scene_count == 1


@pytest.mark.parametrize("seconds", [0, -1, 1.5, True])
def test_invalid_scene_target(seconds):
    with pytest.raises(ChapterPlanError):
        plan_chapters(create_outline(OutlineRequest("AI", 100)), seconds)


def test_duplicate_scene_ids_rejected():
    doc = plan_chapters(create_outline(OutlineRequest("AI", 500))).to_dict()
    doc["chapters"][1]["scene_ids"][0] = "scene_001"
    with pytest.raises(ChapterPlanError):
        validate_chapter_plan(doc)


def test_invalid_chapter_duration_rejected():
    doc = plan_chapters(create_outline(OutlineRequest("AI", 500))).to_dict()
    doc["chapters"][0]["target_duration_seconds"] += 1
    with pytest.raises(ChapterPlanError):
        validate_chapter_plan(doc)


def test_project_outline_to_chapters_roundtrip(project):
    plan = plan_from_project(project)
    saved = save_chapter_plan(project, plan)
    assert saved == project / "story" / "chapters.json"
    assert load_chapter_plan(project) == plan


def test_no_write_during_planning(project):
    plan_from_project(project)
    assert not (project / "story" / "chapters.json").exists()


def test_no_overwrite_by_default(project):
    plan = plan_from_project(project)
    save_chapter_plan(project, plan)
    before = (project / "story" / "chapters.json").read_bytes()
    with pytest.raises(ChapterPlanError, match="already exists"):
        save_chapter_plan(project, plan)
    assert (project / "story" / "chapters.json").read_bytes() == before


def test_source_outline_unchanged(project):
    source = (project / "story" / "outline.json").read_bytes()
    save_chapter_plan(project, plan_from_project(project))
    assert (project / "story" / "outline.json").read_bytes() == source
