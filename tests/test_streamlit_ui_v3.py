"""Source-level regression checks for AI Video Director V3 Streamlit UI.

Reconstructed from pytest output; the original complete test file was not supplied.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def source(filename):
    return (ROOT / filename).read_text(encoding="utf-8")


def test_scene_selection_persisted_in_url():
    text = source("streamlit_app.py") if (ROOT / "streamlit_app.py").exists() else ""
    # Check all Python UI modules, as the scene selector may be in a separate file.
    texts = [text] + [p.read_text(encoding="utf-8") for p in ROOT.glob("streamlit*.py")]
    assert any("query_params" in t and "scene" in t for t in texts)


def test_scene_selector_scoped_by_project():
    texts = [p.read_text(encoding="utf-8") for p in ROOT.glob("streamlit*.py")]
    assert any("project" in t and "scene" in t and "selectbox" in t for t in texts)


def test_scene_preview_present():
    texts = [p.read_text(encoding="utf-8") for p in ROOT.glob("streamlit*.py")]
    assert any("st.video(" in t for t in texts)


def test_version_manager_integrated():
    texts = [p.read_text(encoding="utf-8") for p in ROOT.glob("streamlit*.py")]
    assert any("show_video_versions" in t for t in texts)


def test_version_selection_persisted_in_url():
    text = source("streamlit_video_versions.py")
    assert 'st.query_params.get("video_version"' in text
    assert 'st.query_params["video_version"]' in text


def test_version_qc_approval_and_movie_selection():
    text = source("streamlit_video_versions.py")
    assert "save_version_qc(project, scene, name, checks, overall, approved)" in text
    assert "save_selection(project, scene, name)" in text


def test_movie_preview_present():
    texts = [p.read_text(encoding="utf-8") for p in ROOT.glob("streamlit*.py")]
    assert any("st.video(" in t for t in texts)
