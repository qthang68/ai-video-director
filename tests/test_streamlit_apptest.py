"""AI Video Director Phase 0 regression tests.

Main-app tests are non-destructive. Video-version tests use a standalone
Streamlit component harness pinned to future_earth_2050/scene_001; they do
not change the application's globally selected project.
"""

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "streamlit_app.py"
VIDEO_PROJECT = ROOT / "projects" / "future_earth_2050"
VIDEO_SCENE = "scene_001"


def assert_no_exceptions(at):
    errors = [str(getattr(error, "message", error)) for error in at.exception]
    assert not errors, f"Streamlit exceptions: {errors}"


@pytest.fixture
def app():
    assert APP.is_file(), f"Missing app entrypoint: {APP}"
    at = AppTest.from_file(str(APP), default_timeout=20).run()
    assert_no_exceptions(at)
    return at


def navigate(at, page):
    buttons = [button for button in at.button if button.key == f"nav_{page}"]
    assert len(buttons) == 1, f"Navigation button not found: {page}"
    buttons[0].click().run()
    assert_no_exceptions(at)
    content = "\n".join(
        str(getattr(item, "value", ""))
        for group in ("title", "header", "subheader", "caption", "markdown", "text")
        for item in getattr(at, group)
    ).casefold()
    expected = {"Dashboard": "Project Gallery"}.get(page, page)
    assert expected.casefold() in content, f"Page content not found: {expected}"


def project_widget(at):
    widgets = [widget for widget in at.selectbox if widget.key == "smart_project"]
    assert len(widgets) == 1
    return widgets[0]


def test_app_starts_without_exception(app):
    assert_no_exceptions(app)


def test_app_rerun_without_exception(app):
    app.run()
    assert_no_exceptions(app)


def test_inspect_streamlit_widgets(app):
    groups = (
        "selectbox",
        "button",
        "text_input",
        "radio",
        "checkbox",
        "multiselect",
        "slider",
        "number_input",
        "text_area",
    )
    print("\n=== AI VIDEO DIRECTOR: VISIBLE STREAMLIT WIDGETS ===")
    count = 0
    for group in groups:
        widgets = getattr(app, group)
        count += len(widgets)
        print(f"=== {group.upper()} ({len(widgets)}) ===")
        for widget in widgets:
            print(
                {
                    "key": widget.key,
                    "label": getattr(widget, "label", None),
                    "value": repr(getattr(widget, "value", None))[:160],
                }
            )
    print(f"TOTAL VISIBLE WIDGETS: {count}")
    assert_no_exceptions(app)


@pytest.mark.parametrize(
    "page",
    [
        "Dashboard",
        "Scene Manager",
        "Render Manager",
        "Quality Center",
        "Movie Studio",
        "Publish Center",
    ],
)
def test_navigation(app, page):
    navigate(app, page)


def test_project_selection_persists_on_rerun(app):
    selected = project_widget(app).value
    assert selected is not None
    app.run()
    assert_no_exceptions(app)
    assert project_widget(app).value == selected


def test_project_selection_on_scene_manager(app):
    selected = project_widget(app).value
    navigate(app, "Scene Manager")
    assert project_widget(app).value == selected
    app.run()
    assert_no_exceptions(app)
    assert project_widget(app).value == selected


def test_scene_selection_persists_on_rerun(app):
    navigate(app, "Scene Manager")
    scenes = [
        widget
        for widget in app.selectbox
        if str(widget.key).startswith("inspect_scene_")
    ]
    if not scenes:
        pytest.skip("No scene selector visible")
    key, selected = scenes[0].key, scenes[0].value
    app.run()
    assert_no_exceptions(app)
    assert any(
        widget.key == key and widget.value == selected for widget in app.selectbox
    )


def test_project_switch_opt_in(app):
    pytest.skip("Project switching requires an isolated test workspace")


def _component_harness():
    """Validate known fixture and construct a standalone component script."""
    manifest_path = VIDEO_PROJECT / "output" / "render_manifest.json"
    if not manifest_path.is_file():
        pytest.fail(f"Fixture render manifest missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    info = manifest.get("scenes", {}).get(VIDEO_SCENE, {})
    assert str(info.get("status", "")).lower() == "completed", (
        f"Fixture {VIDEO_SCENE} must be completed in render manifest"
    )
    scene_dir = VIDEO_PROJECT / "scenes" / VIDEO_SCENE
    assert any(scene_dir.glob("*.mp4")), f"No MP4 in {scene_dir}"
    # AppTest.from_string executes this small Streamlit script in its own
    # AppTest session, without loading streamlit_app.py or project selector.
    return (
        "import sys\n"
        "from pathlib import Path\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from streamlit_video_versions import show_video_versions\n"
        f"show_video_versions(Path({str(VIDEO_PROJECT)!r}), {VIDEO_SCENE!r})\n"
    )


@pytest.fixture
def version_app():
    at = AppTest.from_string(_component_harness(), default_timeout=20).run()
    assert_no_exceptions(at)
    return at


def version_widget(at):
    widgets = [
        widget for widget in at.selectbox if widget.label == "Version to inspect"
    ]
    assert len(widgets) == 1, (
        "Version to inspect widget missing; available widgets: "
        f"{[(widget.key, widget.label) for widget in at.selectbox]}"
    )
    return widgets[0]


def test_video_version_manager_widget(version_app):
    widget = version_widget(version_app)
    assert widget.key == f"version_{VIDEO_PROJECT.name}_{VIDEO_SCENE}"
    assert widget.value is not None
    assert widget.options


def test_video_version_selection_persists_on_rerun(version_app):
    before = version_widget(version_app).value
    version_app.run()
    assert_no_exceptions(version_app)
    assert version_widget(version_app).value == before


def test_video_version_manager_does_not_require_qc_submission(version_app):
    # No form submission or approval button is clicked.
    assert version_widget(version_app).value is not None
    version_app.run()
    assert_no_exceptions(version_app)
    assert version_widget(version_app).value is not None
