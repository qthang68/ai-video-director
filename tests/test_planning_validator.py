"""V3.0-B5 cross-layer regression tests; no project data modified."""

from dataclasses import replace

import pytest

from core.chapter_planner import plan_chapters, save_chapter_plan
from core.narration_planner import plan_narration, save_narration_plan
from core.planning_validator import validate_planning, validate_project_planning
from core.scene_planner import plan_scenes, save_scene_index
from core.story_outline import OutlineRequest, create_outline, save_outline


@pytest.fixture
def layers():
    outline = create_outline(OutlineRequest("Future Earth", 1200))
    chapters = plan_chapters(outline)
    scenes = plan_scenes(chapters)
    narration = plan_narration(scenes)
    return outline, chapters, scenes, narration


@pytest.fixture
def project(tmp_path, layers):
    root = tmp_path / "demo_project"
    root.mkdir()
    (root / "project.json").write_text('{"name":"demo_project"}', encoding="utf-8")
    a, b, c, d = layers
    save_outline(root, a)
    save_chapter_plan(root, b)
    save_scene_index(root, c)
    save_narration_plan(root, d)
    return root


def test_complete_plan_valid(layers):
    result = validate_planning(*layers)
    assert result.valid and result.status == "VALID" and result.ready_for_render


def test_warnings_do_not_invalidate_structural_plan(layers):
    result = validate_planning(*layers)
    assert result.warnings and result.valid


def test_outline_chapter_duration_mismatch(layers):
    a, b, c, d = layers
    modified = replace(b, target_duration_seconds=b.target_duration_seconds + 1)
    result = validate_planning(a, modified, c, d)
    assert not result.valid and not result.ready_for_render


def test_chapter_reference_mismatch(layers):
    a, b, c, d = layers
    first = replace(c.scenes[0], chapter_id="chapter_999")
    modified = replace(c, scenes=[first, *c.scenes[1:]])
    result = validate_planning(a, b, modified, d)
    assert not result.valid


def test_scene_duration_mismatch(layers):
    a, b, c, d = layers
    first = replace(c.scenes[0], target_duration_seconds=11)
    modified = replace(c, scenes=[first, *c.scenes[1:]])
    assert not validate_planning(a, b, modified, d).valid


def test_narration_duration_mismatch(layers):
    a, b, c, d = layers
    first = replace(d.scenes[0], scene_duration_seconds=11)
    modified = replace(d, scenes=[first, *d.scenes[1:]])
    assert not validate_planning(a, b, c, modified).valid


def test_narration_wrong_chapter(layers):
    a, b, c, d = layers
    first = replace(d.scenes[0], chapter_id="chapter_002")
    modified = replace(d, scenes=[first, *d.scenes[1:]])
    assert not validate_planning(a, b, c, modified).valid


def test_narration_word_budget_violation(layers):
    a, b, c, d = layers
    first = replace(d.scenes[0], target_word_count=1000)
    modified = replace(
        d, scenes=[first, *d.scenes[1:]], total_word_budget=d.total_word_budget + 982
    )
    assert not validate_planning(a, b, c, modified).valid


def test_project_validation_is_read_only(project):
    paths = sorted((project / "story").glob("*.json"))
    before = {p.name: p.read_bytes() for p in paths}
    report = validate_project_planning(project)
    assert report.valid
    assert {p.name: p.read_bytes() for p in paths} == before


def test_missing_narration_plan_is_invalid(project):
    (project / "story" / "narration_plan.json").unlink()
    report = validate_project_planning(project)
    assert report.status == "INVALID" and report.errors


def test_wrong_topic_detected(layers):
    a, b, c, d = layers
    assert not validate_planning(a, replace(b, topic="Other"), c, d).valid


def test_mismatched_scene_count_detected(layers):
    a, b, c, d = layers
    assert not validate_planning(a, b, c, replace(d, scenes=d.scenes[:-1])).valid
