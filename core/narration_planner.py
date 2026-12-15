"""V3.0-B4 narration budget planner, no AI/TTS/network calls.

Consumes story/scene_index.json, produces story/narration_plan.json on explicit
save. Draft narration is a planning cue, not a generated voiceover script.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from core.scene_planner import SceneIndex, load_scene_index, validate_scene_index

SCHEMA_VERSION = "3.0.0"


class NarrationPlanError(ValueError):
    pass


@dataclass(frozen=True)
class NarrationBeat:
    scene_id: str
    chapter_id: str
    order: int
    scene_duration_seconds: int
    speech_budget_seconds: float
    target_word_count: int
    narration_outline: str
    draft_text: str
    estimated_draft_seconds: float
    requires_script_review: bool


@dataclass(frozen=True)
class NarrationPlan:
    schema_version: str
    topic: str
    language: str
    words_per_minute: int
    speech_fraction: float
    target_duration_seconds: int
    total_word_budget: int
    scenes: list[NarrationBeat]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _int(value: Any, name: str, minimum: int = 1) -> int:
    if type(value) is not int or value < minimum:
        raise NarrationPlanError(f"{name} must be an integer >= {minimum}")
    return value


def _settings(words_per_minute: int, speech_fraction: float) -> None:
    if not 60 <= _int(words_per_minute, "words_per_minute") <= 240:
        raise NarrationPlanError("words_per_minute must be 60..240")
    if type(speech_fraction) not in (float, int) or not 0 < speech_fraction <= 1:
        raise NarrationPlanError("speech_fraction must be in (0, 1]")


def validate_narration_plan(data: dict[str, Any]) -> None:
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise NarrationPlanError("Invalid narration schema version")
    _settings(data.get("words_per_minute"), data.get("speech_fraction"))
    target = _int(data.get("target_duration_seconds"), "target_duration_seconds")
    beats = data.get("scenes")
    if not isinstance(beats, list) or not beats:
        raise NarrationPlanError("scenes must be a nonempty list")
    duration_sum = word_sum = 0
    for i, beat in enumerate(beats, 1):
        if not isinstance(beat, dict) or beat.get("scene_id") != f"scene_{i:03d}" or beat.get("order") != i:
            raise NarrationPlanError("Narration scene order mismatch")
        if not isinstance(beat.get("chapter_id"), str) or not beat["chapter_id"].startswith("chapter_"):
            raise NarrationPlanError("Invalid chapter reference")
        duration = _int(beat.get("scene_duration_seconds"), "scene_duration_seconds")
        budget = beat.get("speech_budget_seconds")
        if type(budget) not in (float, int) or not 0 < budget <= duration:
            raise NarrationPlanError("Invalid speech budget")
        count = _int(beat.get("target_word_count"), "target_word_count", 0)
        max_words = int((budget * data["words_per_minute"] / 60) + 1e-9)
        if count > max_words:
            raise NarrationPlanError("Word budget exceeds speech time")
        if not isinstance(beat.get("narration_outline"), str) or not beat["narration_outline"].strip():
            raise NarrationPlanError("Missing narration outline")
        if not isinstance(beat.get("draft_text"), str):
            raise NarrationPlanError("Invalid draft text")
        if type(beat.get("requires_script_review")) is not bool:
            raise NarrationPlanError("Missing script review flag")
        estimated = beat.get("estimated_draft_seconds")
        if type(estimated) not in (float, int) or estimated < 0 or estimated > budget + 1e-6:
            raise NarrationPlanError("Draft estimated duration exceeds budget")
        if len(beat["draft_text"].split()) * 60 / data["words_per_minute"] > budget + 1e-6:
            raise NarrationPlanError("Draft text is too long")
        duration_sum += duration
        word_sum += count
    if duration_sum != target or word_sum != data.get("total_word_budget"):
        raise NarrationPlanError("Narration totals do not match")


def plan_narration(index: SceneIndex, *, words_per_minute: int = 140,
                   speech_fraction: float = 0.8, language: str = "English") -> NarrationPlan:
    """Budget speech per scene; do not pretend placeholder cues are final scripts."""
    validate_scene_index(index.to_dict())
    _settings(words_per_minute, speech_fraction)
    if not isinstance(language, str) or not language.strip() or len(language) > 35:
        raise NarrationPlanError("Invalid language")
    beats = []
    for scene in index.scenes:
        seconds = scene.target_duration_seconds
        budget = round(seconds * speech_fraction, 4)
        count = int(budget * words_per_minute / 60 + 1e-9)
        # Leave the script empty until authored/reviewed; narration_outline is a cue.
        beats.append(NarrationBeat(
            scene_id=scene.scene_id, chapter_id=scene.chapter_id, order=scene.order,
            scene_duration_seconds=seconds, speech_budget_seconds=budget,
            target_word_count=count, narration_outline=scene.narration_outline,
            draft_text="", estimated_draft_seconds=0.0, requires_script_review=True,
        ))
    result = NarrationPlan(SCHEMA_VERSION, index.topic, language, words_per_minute,
                           float(speech_fraction), index.target_duration_seconds,
                           sum(b.target_word_count for b in beats), beats)
    validate_narration_plan(result.to_dict())
    return result


def plan_from_project(project: str | Path, **kwargs: Any) -> NarrationPlan:
    return plan_narration(load_scene_index(project), **kwargs)


def save_narration_plan(project: str | Path, plan: NarrationPlan, *, overwrite: bool = False) -> Path:
    root = Path(project).resolve()
    if not (root / "project.json").is_file():
        raise NarrationPlanError("Project must contain project.json")
    validate_narration_plan(plan.to_dict())
    story = root / "story"
    if story.is_symlink():
        raise NarrationPlanError("Symlinked story directory is not allowed")
    story.mkdir(exist_ok=True)
    target = story / "narration_plan.json"
    if target.is_symlink():
        raise NarrationPlanError("Symlinked narration file is not allowed")
    if target.exists() and not overwrite:
        raise NarrationPlanError("narration_plan.json already exists")
    fd, temp = tempfile.mkstemp(prefix=".narration_", suffix=".tmp", dir=story)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(plan.to_dict(), stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if target.exists() and not overwrite:
            raise NarrationPlanError("narration_plan.json already exists")
        os.replace(temp, target)
    finally:
        Path(temp).unlink(missing_ok=True)
    return target


def load_narration_plan(project: str | Path) -> NarrationPlan:
    data = json.loads((Path(project) / "story" / "narration_plan.json").read_text(encoding="utf-8"))
    validate_narration_plan(data)
    return NarrationPlan(
        schema_version=data["schema_version"], topic=data["topic"],
        language=data["language"], words_per_minute=data["words_per_minute"],
        speech_fraction=data["speech_fraction"], target_duration_seconds=data["target_duration_seconds"],
        total_word_budget=data["total_word_budget"],
        scenes=[NarrationBeat(**beat) for beat in data["scenes"]],
    )
