"""Read-only project information discovery for Streamlit."""

# Chức năng
# Đọc chủ đề và mô tả từ metadata.
# Đọc kịch bản nếu có.
# Đọc scene.json, prompt.txt và narration.txt.
# Hiển thị mục tiêu và nội dung từng scene.
# Đọc trạng thái job từ video_jobs.json.
# Tính tổng thời lượng dự án.
# Hiển thị nguồn dữ liệu đã sử dụng.
# Nếu thiếu metadata, chương trình sẽ thử lấy thông tin từ scene và kịch bản, thay vì tự tạo nội dung không có căn cứ.

import json
from pathlib import Path

import streamlit as st

METADATA = ("project.json", "metadata.json", "project_manifest.json", "manifest.json")
SCRIPTS = (
    "script.txt",
    "screenplay.txt",
    "story.txt",
    "outline.txt",
    "video_script.txt",
)


def read_text(path, limit=50000):
    try:
        return path.read_text(encoding="utf-8-sig")[:limit].strip()
    except (OSError, UnicodeError):
        return ""


def read_dict(path):
    try:
        data = json.loads(read_text(path, 200000))
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def pick(data, *names):
    for name in names:
        value = data.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def project_information(project):
    project = Path(project).resolve()
    if not project.is_dir():
        raise ValueError("Project directory not found")
    metadata = {}
    sources = []
    for filename in METADATA:
        path = project / filename
        if path.is_file():
            data = read_dict(path)
            if data:
                sources.append(str(path.relative_to(project)))
                for key, value in data.items():
                    if key not in metadata or not metadata[key]:
                        metadata[key] = value
    jobs_path = project / "jobs" / "video_jobs.json"
    jobs = []
    if jobs_path.is_file():
        try:
            parsed = json.loads(read_text(jobs_path, 2000000))
            if isinstance(parsed, list):
                jobs = [j for j in parsed if isinstance(j, dict)]
                sources.append("jobs/video_jobs.json")
        except ValueError:
            pass
    scenes = []
    for scene_dir in sorted((project / "scenes").glob("scene_*")):
        if not scene_dir.is_dir():
            continue
        scene_json = read_dict(scene_dir / "scene.json")
        prompt = read_text(scene_dir / "prompt.txt", 5000)
        narration = read_text(scene_dir / "narration.txt", 5000)
        title = pick(scene_json, "title", "scene_title", "name", "scene_reference")
        job = next((j for j in jobs if j.get("job_id") == scene_dir.name), {})
        scenes.append(
            {
                "scene": scene_dir.name,
                "title": title or job.get("scene_reference") or scene_dir.name,
                "goal": pick(scene_json, "goal", "scene_goal", "description")
                or job.get("scene_goal", ""),
                "narration": narration,
                "prompt": prompt,
                "status": job.get("status", "unknown"),
                "duration": job.get("actual_duration_seconds")
                or job.get("duration_seconds"),
            }
        )
    script = ""
    script_source = None
    for name in SCRIPTS:
        for path in (
            project / name,
            project / "script" / name,
            project / "scripts" / name,
        ):
            if path.is_file():
                script = read_text(path)
                if script:
                    script_source = str(path.relative_to(project))
                    sources.append(script_source)
                    break
        if script:
            break

    title = pick(metadata, "title", "project_title") or project.name

    topic = pick(metadata, "topic", "subject", "title", "project_title")
    if not topic:
        topic = project.name.rsplit("_", 2)[0].replace("_", " ").title()
    description = pick(metadata, "description", "summary", "synopsis", "concept")
    if not description and scenes:
        description = " ".join(str(x["goal"]) for x in scenes[:3] if x["goal"])[:700]
    if not description and script:
        description = script[:700]
    duration = sum(
        float(j.get("actual_duration_seconds") or j.get("duration_seconds") or 0)
        for j in jobs
        if isinstance(
            j.get("actual_duration_seconds") or j.get("duration_seconds") or 0,
            (int, float),
        )
    )
    return {
        "name": project.name,
        "title": title,
        "topic": topic,
        "description": description or "No description found",
        "language": pick(metadata, "language", "target_language") or "Unknown",
        "style": pick(metadata, "style", "visual_style", "video_style") or "Unknown",
        "scenes": scenes,
        "scene_count": len(scenes) or len(jobs),
        "duration_seconds": round(duration, 2),
        "script": script,
        "script_source": script_source,
        "sources": sources,
    }


def show_project_information_v2(project):
    info = project_information(project)
    with st.expander("Project Information", expanded=False):
        st.write("**Project:**", info["name"])
        st.write("**Project Title:**", info["title"])
        st.write("**Topic:**", info["topic"])
        st.write("**Description:**", info["description"])
        st.caption(f"Language: {info['language']} | Style: {info['style']}")
        a, b = st.columns(2)
        a.metric("Scenes", info["scene_count"])
        b.metric("Duration", f"{info['duration_seconds']}s")
        if info["sources"]:
            st.caption("Sources: " + ", ".join(info["sources"]))
        if info["script"]:
            with st.expander("Script preview"):
                st.text(info["script"][:6000])
        if info["scenes"]:
            with st.expander("Scene summaries"):
                for scene in info["scenes"]:
                    st.markdown(f"**{scene['scene']} | {scene['title']}**")
                    st.caption(
                        f"Status: {scene['status']} | Duration: {scene['duration']}"
                    )
                    if scene["goal"]:
                        st.write(scene["goal"])
                    if scene["narration"]:
                        st.text(scene["narration"][:400])
