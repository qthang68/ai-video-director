"""Smart, read-only project selector for Streamlit."""
# Smart Project Selector
# Sửa callback on_change chưa được định nghĩa trong module.
# Cho phép nhận callback từ streamlit_app.py.
# Lưu project được chọn khi người dùng thay đổi Sidebar.

"""Smart, read-only project selector for Streamlit."""
import json
from pathlib import Path

import streamlit as st

from project_information_v2 import project_information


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


def smart_project_selector(projects, key="smart_project", on_change=None):
    """Return a Path from the provided project list without changing data."""
    if not projects:
        st.info("No projects available")
        return None
    projects = [Path(p) for p in projects]
    labels = {}
    for project in projects:
        try:
            info = project_information(project)
            topic = info["topic"] or project.name
        except (OSError, ValueError, TypeError):
            topic = project.name
        topic = " ".join(str(topic).split())
        labels[project] = f"{topic[:35]} | {_status(project)} | {project.name[-15:]}"
    return st.selectbox(
        "Project",
        projects,
        format_func=lambda p: labels[p],
        key=key,
        on_change=on_change,
        help="Topic, render progress and project identifier.",
    )
