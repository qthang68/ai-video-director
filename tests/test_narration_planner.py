"""V3.0-B4 narration tests: all writes use tmp_path."""

import pytest

from core.chapter_planner import plan_chapters, save_chapter_plan
from core.narration_planner import (
    NarrationPlanError,
    load_narration_plan,
    plan_from_project,
    save_narration_plan,
    validate_narration_plan,
)
from core.scene_planner import plan_scenes, save_scene_index
from core.story_outline import OutlineRequest, create_outline, save_outline


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "demo_project"
    root.mkdir()
    (root / "project.json").write_text('{"name":"demo_project"}', encoding="utf-8")
    outline = create_outline(OutlineRequest("Future Earth 2050", 1200))
    save_outline(root, outline)
    chapters = plan_chapters(outline)
    save_chapter_plan(root, chapters)
    save_scene_index(root, plan_scenes(chapters))
    return root


def test_20_minute_narration_has_120_beats(project):
    plan = plan_from_project(project)
    assert len(plan.scenes) == 120
    assert plan.target_duration_seconds == 1200
    assert plan.scenes[0].target_word_count == 18  # floor(10 * .8 * 140 / 60)


def test_each_beat_fits_scene_duration(project):
    plan = plan_from_project(project)
    assert all(
        beat.speech_budget_seconds <= beat.scene_duration_seconds
        for beat in plan.scenes
    )
    assert all(
        beat.target_word_count * 60 / plan.words_per_minute
        <= beat.speech_budget_seconds
        for beat in plan.scenes
    )


def test_drafts_are_empty_until_review(project):
    plan = plan_from_project(project)
    assert all(
        beat.draft_text == "" and beat.requires_script_review for beat in plan.scenes
    )


def test_word_budget_changes_with_wpm(project):
    slow = plan_from_project(project, words_per_minute=120)
    fast = plan_from_project(project, words_per_minute=160)
    assert slow.total_word_budget < fast.total_word_budget


@pytest.mark.parametrize(
    "wpm,fraction", [(0, 0.8), (241, 0.8), (140, 0), (140, 1.1), (True, 0.8)]
)
def test_invalid_settings_rejected(project, wpm, fraction):
    with pytest.raises(NarrationPlanError):
        plan_from_project(project, words_per_minute=wpm, speech_fraction=fraction)


def test_invalid_total_words_rejected(project):
    data = plan_from_project(project).to_dict()
    data["total_word_budget"] += 1
    with pytest.raises(NarrationPlanError, match="totals"):
        validate_narration_plan(data)


def test_oversized_draft_rejected(project):
    data = plan_from_project(project).to_dict()
    data["scenes"][0]["draft_text"] = "word " * 100
    with pytest.raises(NarrationPlanError):
        validate_narration_plan(data)


def test_roundtrip(project):
    plan = plan_from_project(project)
    save_narration_plan(project, plan)
    assert load_narration_plan(project) == plan


def test_planning_is_read_only(project):
    plan_from_project(project)
    assert not (project / "story" / "narration_plan.json").exists()


def test_no_overwrite_by_default(project):
    plan = plan_from_project(project)
    target = save_narration_plan(project, plan)
    before = target.read_bytes()
    with pytest.raises(NarrationPlanError, match="already exists"):
        save_narration_plan(project, plan)
    assert target.read_bytes() == before


def test_scene_index_not_modified(project):
    original = (project / "story" / "scene_index.json").read_bytes()
    save_narration_plan(project, plan_from_project(project))
    assert (project / "story" / "scene_index.json").read_bytes() == original
