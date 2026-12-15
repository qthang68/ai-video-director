"""V3.0-B6 Planning Studio component. No paid APIs or rendering.

Import show_planning_studio and pass a trusted project Path. Default is
read-only; explicit saving is allowed only with allow_writes=True.
"""

from pathlib import Path

import streamlit as st

from core.chapter_planner import plan_chapters, save_chapter_plan
from core.narration_planner import plan_narration, save_narration_plan
from core.planning_validator import validate_planning, validate_project_planning
from core.scene_planner import plan_scenes, save_scene_index
from core.story_outline import OutlineRequest, create_outline, save_outline


def build_preview(
    topic,
    minutes,
    language,
    style,
    audience,
    chapter_seconds,
    scene_seconds,
    wpm,
    speech_fraction,
):
    """Pure in-memory planning; returns four layers and validation report."""
    outline = create_outline(
        OutlineRequest(
            topic=topic,
            target_duration_seconds=int(minutes * 60),
            language=language,
            style=style,
            audience=audience,
            chapter_target_seconds=chapter_seconds,
        )
    )
    chapters = plan_chapters(outline, scene_target_seconds=scene_seconds)
    scenes = plan_scenes(chapters)
    narration = plan_narration(
        scenes, words_per_minute=wpm, speech_fraction=speech_fraction, language=language
    )
    report = validate_planning(outline, chapters, scenes, narration)
    return outline, chapters, scenes, narration, report


def show_planning_studio(project: str | Path, *, allow_writes: bool = False) -> None:
    """Render a read-only preview and optional guarded save to four manifests."""
    project = Path(project)
    st.subheader("Planning Studio V3")
    st.caption(f"Active project: {project.name}")
    with st.form(key=f"planning_form_{project.name}"):
        topic = st.text_input("Topic", value=project.name.replace("_", " "))
        minutes = st.number_input(
            "Target duration (minutes)", min_value=1, max_value=1440, value=20, step=1
        )
        language = st.text_input("Language", value="English")
        style = st.text_input("Style", value="documentary")
        audience = st.text_input("Audience", value="general")
        chapter_seconds = st.number_input(
            "Chapter target (seconds)", min_value=1, max_value=86400, value=240
        )
        scene_seconds = st.number_input(
            "Scene target (seconds)", min_value=1, max_value=3600, value=10
        )
        wpm = st.number_input(
            "Narration words per minute", min_value=60, max_value=240, value=140
        )
        speech_fraction = st.slider(
            "Narration time fraction", min_value=0.1, max_value=1.0, value=0.8, step=0.1
        )
        preview = st.form_submit_button("Preview planning")
    if preview:
        try:
            layers = build_preview(
                topic,
                minutes,
                language,
                style,
                audience,
                chapter_seconds,
                scene_seconds,
                wpm,
                speech_fraction,
            )
            st.session_state[f"planning_preview_{project.name}"] = layers
        except (ValueError, TypeError, KeyError) as exc:
            st.error(f"Planning preview failed: {exc}")
            st.session_state.pop(f"planning_preview_{project.name}", None)
    layers = st.session_state.get(f"planning_preview_{project.name}")
    if layers:
        outline, chapters, scenes, narration, report = layers
        st.metric("Chapters", len(chapters.chapters))
        st.metric("Planned scenes", scenes.scene_count)
        st.metric("Duration (seconds)", scenes.target_duration_seconds)
        st.markdown("#### Chapters")
        st.dataframe(
            [
                {
                    "chapter": c.chapter_id,
                    "title": c.title,
                    "duration": c.target_duration_seconds,
                    "scenes": c.planned_scene_count,
                }
                for c in chapters.chapters
            ],
            hide_index=True,
        )
        st.markdown("#### Scenes (first 20)")
        st.dataframe(
            [
                {
                    "scene": s.scene_id,
                    "chapter": s.chapter_id,
                    "duration": s.target_duration_seconds,
                    "goal": s.scene_goal,
                }
                for s in scenes.scenes[:20]
            ],
            hide_index=True,
        )
        st.markdown("#### Narration (first 20)")
        st.dataframe(
            [
                {
                    "scene": b.scene_id,
                    "word_budget": b.target_word_count,
                    "speech_seconds": b.speech_budget_seconds,
                }
                for b in narration.scenes[:20]
            ],
            hide_index=True,
        )
        if report.valid:
            st.success("Planning validation: VALID")
        else:
            for error in report.errors:
                st.error(error)
        if not allow_writes:
            st.info("Read-only preview. Saving is disabled.")
        elif report.valid:
            with st.form(key=f"planning_save_form_{project.name}"):
                confirmation = st.text_input(
                    f"Type SAVE {project.name} to save planning"
                )
                submitted = st.form_submit_button("Save planning manifests")
            if submitted:
                if confirmation != f"SAVE {project.name}":
                    st.error("Save confirmation does not match")
                else:
                    paths = [
                        project / "story" / filename
                        for filename in (
                            "outline.json",
                            "chapters.json",
                            "scene_index.json",
                            "narration_plan.json",
                        )
                    ]
                    if any(p.exists() for p in paths):
                        st.error(
                            "Planning files already exist. No files were overwritten."
                        )
                    else:
                        try:
                            save_outline(project, outline)
                            save_chapter_plan(project, chapters)
                            save_scene_index(project, scenes)
                            save_narration_plan(project, narration)
                            st.success("Planning manifests saved")
                        except (OSError, ValueError) as exc:
                            st.error(
                                f"Saving stopped: {exc}. Check for partial files before retrying."
                            )
    st.markdown("#### Existing project planning")
    if st.button("Validate saved planning", key=f"validate_planning_{project.name}"):
        report = validate_project_planning(project)
        if report.valid:
            st.success("Saved planning: VALID")
        else:
            for error in report.errors:
                st.error(error)
        st.caption(f"Warnings: {len(report.warnings)}")
