"""V3.0-B3 Scene Planner tests. All writes confined to pytest tmp_path."""

import pytest

from core.chapter_planner import plan_chapters, save_chapter_plan
from core.scene_planner import (
    ScenePlanError,
    load_scene_index,
    plan_from_project,
    plan_scenes,
    save_scene_index,
    validate_scene_index,
)
from core.story_outline import OutlineRequest, create_outline, save_outline


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "demo_project"
    root.mkdir()
    (root / "project.json").write_text('{"name":"demo_project"}', encoding="utf-8")
    outline = create_outline(OutlineRequest("Future Earth 2050", 1200))
    save_outline(root, outline)
    save_chapter_plan(root, plan_chapters(outline))
    return root


def make_index(duration=1200):
    return plan_scenes(
        plan_chapters(create_outline(OutlineRequest("Future Earth", duration)))
    )


def test_20_minute_video_has_120_scenes():
    index = make_index()
    assert index.scene_count == 120
    assert index.scenes[0].scene_id == "scene_001"
    assert index.scenes[-1].scene_id == "scene_120"


def test_duration_exact_per_chapter():
    index = make_index()
    for chapter in range(1, 6):
        scenes = [s for s in index.scenes if s.chapter_order == chapter]
        assert len(scenes) == 24
        assert sum(s.target_duration_seconds for s in scenes) == 240


def test_non_divisible_duration_exact():
    index = make_index(101)
    assert sum(s.target_duration_seconds for s in index.scenes) == 101
    assert all(s.target_duration_seconds > 0 for s in index.scenes)


def test_scene_has_prompt_and_narration_fields():
    scene = make_index().scenes[0]
    assert scene.scene_goal and scene.visual_direction and scene.narration_outline
    assert scene.prompt_requirements
    assert scene.scene_file == "scenes/scene_001/scene.json"


def test_generation_is_deterministic():
    assert make_index() == make_index()


def test_duplicate_or_out_of_order_scene_rejected():
    data = make_index().to_dict()
    data["scenes"][1]["scene_id"] = "scene_001"
    with pytest.raises(ScenePlanError):
        validate_scene_index(data)


def test_invalid_chapter_reference_rejected():
    data = make_index().to_dict()
    data["scenes"][0]["chapter_id"] = "chapter_999"
    with pytest.raises(ScenePlanError, match="Chapter reference"):
        validate_scene_index(data)


def test_invalid_duration_rejected():
    data = make_index().to_dict()
    data["scenes"][0]["target_duration_seconds"] += 1
    with pytest.raises(ScenePlanError, match="durations"):
        validate_scene_index(data)


def test_unsafe_scene_path_rejected():
    data = make_index().to_dict()
    data["scenes"][0]["scene_file"] = "../../outside.json"
    with pytest.raises(ScenePlanError, match="scene_file"):
        validate_scene_index(data)


def test_project_roundtrip(project):
    index = plan_from_project(project)
    saved = save_scene_index(project, index)
    assert saved == project / "story" / "scene_index.json"
    assert load_scene_index(project) == index


def test_planning_is_read_only(project):
    plan_from_project(project)
    assert not (project / "story" / "scene_index.json").exists()


def test_existing_scene_index_not_overwritten(project):
    index = plan_from_project(project)
    path = save_scene_index(project, index)
    before = path.read_bytes()
    with pytest.raises(ScenePlanError, match="already exists"):
        save_scene_index(project, index)
    assert path.read_bytes() == before


def test_source_files_unchanged(project):
    outline = (project / "story" / "outline.json").read_bytes()
    chapters = (project / "story" / "chapters.json").read_bytes()
    save_scene_index(project, plan_from_project(project))
    assert (project / "story" / "outline.json").read_bytes() == outline
    assert (project / "story" / "chapters.json").read_bytes() == chapters
