"""Smart, read-only project selector for Streamlit."""
# Smart Project Selector
# Sửa callback on_change chưa được định nghĩa trong module.
# Cho phép nhận callback từ streamlit_app.py.
# Lưu project được chọn khi người dùng thay đổi Sidebar.

"""Smart, read-only project selector for Streamlit."""
import json
from pathlib import Path

import streamlit as st


def _status(project):
    out = project / "output"
    approval = out / "final_movie_approval.json"
    movie = out / "movie_complete.mp4"
    history = out / "publish_history.json"
    if approval.is_file() and movie.is_file():
        # Only a label, not an integrity assertion. Main dashboard checks SHA256.
        try:
            data = json.loads(approval.read_text(encoding="utf-8"))
            if data.get("human_review") == "APPROVED":
                if history.is_file():
                    return "CHECK PUBLISH HISTORY"
                return "REVIEW APPROVED"
        except (OSError, ValueError):
            pass
    jobs = project / "jobs" / "video_jobs.json"
    if jobs.is_file():
        try:
            rows = json.loads(jobs.read_text(encoding="utf-8"))
            if isinstance(rows, list) and rows:
                done = sum(
                    isinstance(j, dict) and j.get("status") == "completed" for j in rows
                )
                return f"RENDER {done}/{len(rows)}"
        except (OSError, ValueError):
            pass
    return "NEW / UNKNOWN"


def _project_title(project):
    metadata_file = project / "project.json"

    try:
        data = json.loads(metadata_file.read_text(encoding="utf-8-sig"))

        if isinstance(data, dict):
            title = data.get("title")

            if isinstance(title, str) and title.strip():
                return " ".join(title.split())

    except (OSError, ValueError):
        pass

    return project.name


def smart_project_selector(projects, key="smart_project", on_change=None):
    """Return a Path from the provided project list without changing data."""
    if not projects:
        st.info("No projects available")
        return None
    projects = [Path(p) for p in projects]

    labels = {}

    for project in projects:
        title = _project_title(project)

        labels[project] = f"{title[:35]} | {_status(project)} | {project.name[-15:]}"
    st.markdown(
        '<span class="hero-title" style="font-size:16px;">Select Project</span>',
        unsafe_allow_html=True,
    )

    # RC1-FIX-08E: Refresh widget identity when project labels change.
    import hashlib

    labels_signature = "|".join(f"{p.name}:{labels[p]}" for p in projects)

    widget_version = hashlib.sha256(labels_signature.encode("utf-8")).hexdigest()[:12]

    widget_key = f"{key}_{widget_version}"

    # Canonical project selection.
    current = st.session_state.get(key)

    if isinstance(current, str):
        current = next(
            (p for p in projects if p.name == current),
            None,
        )

    if current not in projects:
        current = projects[0]

    # Synchronize the widget with selections made from Project Gallery.
    sync_from_card = st.session_state.pop("sync_project_from_card", False)

    if sync_from_card or widget_key not in st.session_state:
        st.session_state[widget_key] = current

    selected = st.selectbox(
        "Select Project",
        projects,
        index=projects.index(current),
        format_func=lambda p: labels[p],
        key=widget_key,
        help="Topic, render progress and project identifier.",
        label_visibility="collapsed",
    )

    # Persist only when the selected project actually changes.
    if selected != current:
        st.session_state[key] = selected

        if on_change is not None:
            on_change()
    else:
        st.session_state[key] = current

    return selected
