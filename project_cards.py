"""Read-only, clickable Streamlit project cards."""

# Module sử dụng dữ liệu từ project_information_v2.py.
# 2. Chức năng Project Cards
# Mỗi thẻ project hiển thị:
# Chủ đề: Tên chủ đề video.
# Mô tả: Tóm tắt nội dung dự án.
# Scenes: Tổng số cảnh.
# Duration: Tổng thời lượng.
# Thumbnail: Ảnh đại diện nếu có.
# Select Project: Nút chọn dự án.
# Currently Selected: Đánh dấu dự án đang chọn.
# Giao diện sử dụng hai cột để tận dụng không gian Dashboard.

import json
from pathlib import Path

import streamlit as st

from project_information_v2 import project_information


def get_project_title(project):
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


def show_project_cards(projects, selected_project=None, on_select=None):
    """Render cards. on_select(Path) can update the app's project session state."""
    st.subheader("Project Gallery")
    if not projects:
        st.info("No projects found.")
        return
    columns = st.columns(2)
    for index, raw in enumerate(projects):
        project = Path(raw)
        with columns[index % 2], st.container(border=True):
            try:
                info = project_information(project)
            except (OSError, ValueError, TypeError):
                info = {
                    "topic": project.name,
                    "description": "No description available",
                    "scene_count": 0,
                    "duration_seconds": 0,
                }
            # Only display a real thumbnail if one already exists.
            images = [
                project / "thumbnail.png",
                project / "thumbnail.jpg",
                project / "output" / "thumbnail.jpg",
            ]
            image = next((p for p in images if p.is_file()), None)
            if image:
                st.image(str(image), use_container_width=True)
            st.markdown("#### " + get_project_title(project)[:90])
            st.caption(project.name)
            st.write(str(info["description"])[:220])
            a, b = st.columns(2)
            a.metric("Scenes", info["scene_count"])
            b.metric("Duration", f"{info['duration_seconds']}s")
            if selected_project is not None and Path(selected_project) == project:
                st.success("Currently selected")
            if on_select:
                st.button(
                    "Select project",
                    key="project_card_" + project.name,
                    use_container_width=True,
                    on_click=on_select,
                    args=(project,),
                )

            else:
                st.button(
                    "Select project",
                    key="project_card_" + project.name,
                    use_container_width=True,
                    on_click=lambda selected=project: st.session_state.update(
                        selected_project_name=selected.name
                    ),
                )
