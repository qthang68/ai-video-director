"""V3.0-B1 tests: all writes are confined to pytest tmp_path."""
import json
from dataclasses import replace

import pytest
from core.story_outline import (
    OutlineError, OutlineRequest, create_outline, load_outline, save_outline,
    validate_outline,
)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "demo_project"
    root.mkdir()
    (root / "project.json").write_text('{"name":"demo_project"}', encoding="utf-8")
    return root


def test_20_minute_outline_has_five_chapters():
    outline = create_outline(OutlineRequest("Future Earth 2050", 1200))
    assert len(outline.chapters) == 5
    assert [c.target_duration_seconds for c in outline.chapters] == [240] * 5


def test_non_divisible_duration_is_exact():
    outline = create_outline(OutlineRequest("AI", 1001))
    assert sum(c.target_duration_seconds for c in outline.chapters) == 1001
    assert all(c.target_duration_seconds > 0 for c in outline.chapters)


def test_chapter_ids_are_stable_and_ordered():
    a = create_outline(OutlineRequest("AI", 800))
    b = create_outline(OutlineRequest("AI", 800))
    assert a == b
    assert [c.chapter_id for c in a.chapters] == [f"chapter_{i:03d}" for i in range(1, 5)]


def test_short_video_has_no_empty_chapters():
    result = create_outline(OutlineRequest("AI", 1))
    assert len(result.chapters) == 1
    assert result.chapters[0].target_duration_seconds == 1


@pytest.mark.parametrize("topic,duration", [("", 100), ("AI", 0), ("AI", -1), ("AI", 86401)])
def test_invalid_inputs_rejected(topic, duration):
    with pytest.raises(OutlineError):
        create_outline(OutlineRequest(topic, duration))


def test_too_many_chapters_rejected():
    with pytest.raises(OutlineError, match="exceeds"):
        create_outline(OutlineRequest("AI", 1000, chapter_target_seconds=1))


def test_validator_rejects_wrong_duration():
    document = create_outline(OutlineRequest("AI", 500)).to_dict()
    document["chapters"][0]["target_duration_seconds"] += 1
    with pytest.raises(OutlineError, match="durations"):
        validate_outline(document)


def test_save_and_load_are_lossless(project):
    outline = create_outline(OutlineRequest("Future Earth", 600, language="English"))
    saved = save_outline(project, outline)
    assert saved == project / "story" / "outline.json"
    assert load_outline(project) == outline


def test_save_never_overwrites_by_default(project):
    outline = create_outline(OutlineRequest("AI", 60))
    save_outline(project, outline)
    before = (project / "story" / "outline.json").read_bytes()
    with pytest.raises(OutlineError, match="already exists"):
        save_outline(project, outline)
    assert (project / "story" / "outline.json").read_bytes() == before


def test_explicit_overwrite_only_changes_outline(project):
    old = create_outline(OutlineRequest("AI", 60))
    new = create_outline(OutlineRequest("Future", 120))
    original_project = (project / "project.json").read_bytes()
    save_outline(project, old)
    save_outline(project, new, overwrite=True)
    assert load_outline(project) == new
    assert (project / "project.json").read_bytes() == original_project


def test_creation_is_read_only(project):
    create_outline(OutlineRequest("AI", 600))
    assert not (project / "story").exists()
