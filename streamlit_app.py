"""AI Video Director - Streamlit Control Center MVP.
Run from project root: streamlit run streamlit_app.py
Read-only first release: no paid API calls or backend mutations.
"""
# 1. Các chức năng được giữ nguyên
# Dashboard v2.5 và giao diện CSS.
# Smart Project Selector.
# Project Information v2.
# Project Cards.
# Render One Scene.
# Multi-Project Run QC.
# Auto Fix Metadata.
# Reset Invalid Video Jobs.
# Movie Studio.
# Publish Center.
# 2. Chức năng mới
# Create Project cho phép:
# Nhập tên project và chủ đề.
# Nhập mô tả.
# Chọn ngôn ngữ.
# Tùy chỉnh Omni Prompt.
# Tùy chỉnh Narration.
# Tạo một scene ở trạng thái pending.
# Không gọi Gemini API và không phát sinh chi phí render.
# 3. Sửa thêm lỗi Project Cards
# Mình cũng điều chỉnh cơ chế đồng bộ lựa chọn project để tránh lỗi: StreamlitWidgetAlreadyInstantiatedError
# 1. Chức năng mới: Active Project Header
# Các trang sẽ hiển thị thông tin project ngay phía trên nội dung.
# Ví dụ:
# ACTIVE PROJECT
# future_earth_2050
# Render Manager | All actions apply to this project
# Áp dụng cho:
# ✅ Scene Manager
# ✅ Render Manager
# ✅ Quality Center
# ✅ Movie Studio
# ✅ Publish Center
# ✅ Create Project
# Dashboard vẫn giữ header hiện tại để tránh trùng lặp.
# Chức năng mới
# Web App sẽ nhớ trang cuối cùng bạn đang làm việc:
# Dashboard
# Create Project
# Scene Manager
# Render Manager
# Quality Center
# Movie Studio
# Publish Center

# Quy tắc hoạt động mới: Điều kiện mở QC Checklist
# Render Status	MP4	QC Editor
# pending	Chưa có	🔒 Khóa
# running	Chưa hoàn thành	🔒 Khóa
# failed	Bất kỳ	🔒 Khóa
# completed	Thiếu MP4	🔒 Khóa
# completed	MP4 không hợp lệ	🔒 Khóa
# completed	MP4 hợp lệ	✅ Cho phép
# 2. Kiểm tra FFprobe
# Hệ thống xác nhận:
# File video.mp4 tồn tại.
# File không rỗng.
# FFprobe đọc được thông tin video.
# Thời lượng lớn hơn 0.
# Chiều rộng và chiều cao hợp lệ.
# Lưu ý: Kiểm tra này chưa thay thế việc phát thử toàn bộ video để phát hiện lỗi hình ảnh hoặc âm thanh.

# 2. Chức năng đã xây dựng
# ✅ Tự phát hiện các file .mp4 trong thư mục scene.
# ✅ Hỗ trợ tên phiên bản khác nhau.
# ✅ Video Preview và FFprobe.
# ✅ QC riêng cho từng phiên bản.
# ✅ Lưu lựa chọn vào movie_scene_overrides.json.
# ✅ Không tự động kế thừa QC PASS từ video gốc.
# ✅ Không gọi Gemini API.

import hashlib
import json
import subprocess
from datetime import UTC
from pathlib import Path

import streamlit as st

from project_cards import show_project_cards
from project_information_v2 import show_project_information_v2
from qc_summary_dashboard import show_qc_summary
from smart_project_selector import smart_project_selector
from streamlit_batch_ui import show_batch_render
from streamlit_planning_studio import show_planning_studio
from streamlit_project_schema import show_project_schema_manager
from streamlit_render_integration import render_one_scene_panel
from streamlit_video_versions import show_video_versions
from test_project_generator import create_test_project

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects"

PROJECT_SELECTION_FILE = Path(__file__).resolve().parent / ".selected_project.json"


def load_selected_project():

    if not PROJECT_SELECTION_FILE.exists():
        return None

    try:
        data = json.loads(PROJECT_SELECTION_FILE.read_text(encoding="utf-8"))

        return data.get("project")

    except (OSError, ValueError, AttributeError):
        return None


def save_selected_project():
    project = st.session_state.get("smart_project")

    if project is None:
        return

    if isinstance(project, Path):
        project_name = project.name
    elif isinstance(project, str):
        project_name = project
    else:
        st.error("Invalid project selection type.")
        return

    if not project_name:
        st.error("Invalid project selection.")
        return

    PROJECT_SELECTION_FILE.write_text(
        json.dumps({"project": project_name}),
        encoding="utf-8",
    )


st.set_page_config(page_title="AI Video Director", page_icon="🎬", layout="wide")


# Dashboard v2 visual system. All styles are scoped to Streamlit components.
st.markdown(
    """
<style>
.block-container {
    max-width: 100%;
    padding-top: 2rem;
    padding-bottom: 1.5rem;
}
[data-testid="stSidebar"] {background: var(--st-secondary-background-color);}
[data-testid="stSidebar"] .hero-title {
    color: var(--text-color);
}
.hero-panel {border:1px solid rgba(148,163,184,.22); border-radius:18px;
 padding:14px 20px; background:linear-gradient(115deg,#14233a,#172b47 60%,#173b4b);
 margin-bottom:8px;}
.hero-eyebrow {color:#93c5fd;font-size:.82rem;font-weight:700;letter-spacing:.12em;}
.hero-title {color:#f8fafc;font-size:1.32rem;font-weight:750;margin:4px 0;overflow-wrap:anywhere;}
.hero-sub {color:#cbd5e1;font-size:.94rem;}
.section-title {font-size:1.13rem;font-weight:700;margin:12px 0 7px;}
.status-chip {display:inline-block;padding:6px 12px;border-radius:999px;
 font-weight:700;font-size:.78rem;letter-spacing:.02em;max-width:100%;overflow-wrap:anywhere;}
.chip-green {color:#bbf7d0;background:#14532d;}
.chip-blue {color:#bfdbfe;background:#1e3a8a;}
.chip-amber {color:#fde68a;background:#78350f;}
.chip-red {color:#fecaca;background:#7f1d1d;}
.chip-gray {color:#e2e8f0;background:#334155;}
.status-card {border:1px solid rgba(148,163,184,.24);border-radius:14px;
 padding:11px;background:rgba(51,65,85,.18);min-height:78px;}
.status-label {font-size:.82rem;color:#94a3b8;margin-bottom:6px;}
@media(max-width:640px){.hero-panel{padding:18px}.hero-title{font-size:1.35rem}}
[data-testid="stSidebar"] .stButton button {text-align:left;justify-content:flex-start;border-radius:8px;min-height:33px;padding:4px 10px;}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {gap:0.25rem;}
[data-testid="stMetric"] {padding:0;}
[data-testid="stMetricValue"] {font-size:1.35rem;}
[data-testid="stMetricLabel"] {font-size:.77rem;}
[data-testid="stProgress"] {margin-top:-5px;}
[data-testid="stHorizontalBlock"] {gap:.6rem;}
[data-testid="stSidebarCollapseButton"],
[data-testid="stSidebarCollapseButton"] button,
[data-testid="stSidebarCollapseButton"] svg {
    opacity: 1 !important;
    visibility: visible !important;
}

[data-testid="stSidebarCollapseButton"] svg {
    color: var(--text-color);
}
</style>
""",
    unsafe_allow_html=True,
)


def status_chip(status):
    from html import escape

    value = str(status or "UNKNOWN")
    if value in ("HEALTHY", "APPROVED", "PASS", "COMPLETED", "PUBLISHED"):
        css = "chip-green"
    elif value in ("READY_FOR_PUBLISH", "READY"):
        css = "chip-blue"
    elif value in ("WARNING", "PENDING", "NOT_READY"):
        css = "chip-amber"
    elif value in ("FAIL", "FAILED", "ERROR", "EXPIRED"):
        css = "chip-red"
    else:
        css = "chip-gray"
    return f'<span class="status-chip {css}">{escape(value.replace("_", " "))}</span>'


def status_card(label, status):
    from html import escape

    st.markdown(
        f'<div class="status-card"><div class="status-label">{escape(label)}</div>'
        f"{status_chip(status)}</div>",
        unsafe_allow_html=True,
    )


def navigate(page):
    st.session_state["page"] = page
    save_selected_page(page)
    st.rerun()


def read_json(path, fallback=None):
    if not path.is_file():
        return fallback
    try:
        with path.open("r", encoding="utf-8") as stream:
            return json.load(stream)
    except (OSError, ValueError, TypeError):
        return fallback


def latest(directory, pattern):
    files = sorted(
        directory.glob(pattern),
        key=lambda p: (p.stat().st_mtime_ns, p.name),
        reverse=True,
    )
    return files[0] if files else None


def projects_list():
    if not PROJECTS.is_dir():
        return []
    return sorted(
        (p for p in PROJECTS.iterdir() if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def state(project):
    out = project / "output"
    render = read_json(out / "render_manifest.json", {})
    qc_path = latest(out, "qc_report_*.json")
    qc = read_json(qc_path, {}) if qc_path else {}
    final_qc_path = latest(out, "final_movie_qc_*.json")
    final_qc = read_json(final_qc_path, {}) if final_qc_path else {}
    approval = read_json(out / "final_movie_approval.json", {})
    history = read_json(out / "publish_history.json", [])
    if not isinstance(history, list):
        history = []
    movie = out / "movie_complete.mp4"
    video_hash = sha256(movie) if movie.is_file() else None
    approval_valid = bool(
        video_hash
        and approval.get("project") == project.name
        and approval.get("human_review") == "APPROVED"
        and approval.get("video_sha256") == video_hash
    )
    qc_fresh = bool(
        movie.is_file()
        and final_qc_path
        and movie.stat().st_mtime_ns <= final_qc_path.stat().st_mtime_ns
        and final_qc.get("technical_pass") is True
        and final_qc.get("error_count") == 0
    )
    if qc_fresh and final_qc.get("video_sha256"):
        qc_fresh = final_qc["video_sha256"] == video_hash
    if qc_fresh and approval_valid:
        qc_fresh = approval.get("qc_report") == final_qc_path.name
    render_ready = (
        render.get("scene_count", 0) > 0
        and render.get("completed") == render.get("scene_count")
        and render.get("failed", 0) == 0
        and render.get("ready_for_merge") is True
    )
    ready = (
        render_ready
        and qc.get("health") == "HEALTHY"
        and movie.is_file()
        and qc_fresh
        and approval_valid
    )
    published = next(
        (
            r
            for r in reversed(history)
            if isinstance(r, dict)
            and r.get("event") == "PUBLISH_RECORDED"
            and r.get("project") == project.name
            and r.get("video_sha256") == video_hash
            and r.get("platform")
            and r.get("publication_reference")
        ),
        None,
    )
    status = (
        "PUBLISHED"
        if ready and published
        else "READY_FOR_PUBLISH"
        if ready
        else "NOT_READY"
    )
    return {
        "render": render,
        "qc": qc,
        "final_qc": final_qc,
        "approval": approval,
        "approval_valid": approval_valid,
        "qc_fresh": qc_fresh,
        "history": history,
        "movie": movie,
        "status": status,
        "render_ready": render_ready,
        "video_hash": video_hash,
    }


def metric_row(values):
    columns = st.columns(len(values))
    for column, (label, value) in zip(columns, values):
        column.metric(label, value)


def show_project_overview(project, data):
    render, qc = data["render"], data["qc"]
    from html import escape

    st.markdown(
        '<div class="hero-panel">'
        '<div class="hero-eyebrow">CURRENT PROJECT</div>'
        f'<div class="hero-title">{escape(get_project_title(project))}</div>'
        f'<div class="hero-sub">{render.get("scene_count", 0)} scenes &nbsp;|&nbsp; '
        f"{escape(str(render.get('render_engine') or 'Unknown engine'))} &nbsp;|&nbsp; "
        f"{render.get('completion_rate', 0)}% complete</div></div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="section-title">Production progress</div>', unsafe_allow_html=True
    )
    metric_row(
        [
            ("Scenes", render.get("scene_count", 0)),
            ("Completed", render.get("completed", 0)),
            ("Failed", render.get("failed", 0)),
            ("Render %", f"{render.get('completion_rate', 0)}%"),
        ]
    )
    try:
        fraction = float(render.get("completion_rate", 0) or 0) / 100
        st.progress(min(1.0, max(0.0, fraction)))
    except (ValueError, TypeError):
        st.progress(0.0)
    st.markdown(
        '<div class="section-title">Quality and publishing</div>',
        unsafe_allow_html=True,
    )
    cards = st.columns(4)
    for column, label, status in zip(
        cards,
        ("Pipeline QC", "Final QC", "Human Review", "Publish Status"),
        (
            qc.get("health", "UNKNOWN"),
            data["final_qc"].get("health", "UNKNOWN"),
            "APPROVED" if data["approval_valid"] else "PENDING",
            data["status"],
        ),
    ):
        with column:
            status_card(label, status)
    st.caption(
        "Publish readiness requires completed rendering, healthy QC, fresh final QC and a matching approval SHA256."
    )
    st.markdown(
        '<div class="section-title">Quick actions</div>', unsafe_allow_html=True
    )
    actions = st.columns(4)
    for column, label, page in zip(
        actions,
        ("View scenes", "Quality center", "Open movie studio", "Publish readiness"),
        ("Scene Manager", "Quality Center", "Movie Studio", "Publish Center"),
    ):
        with column:
            if st.button(label, use_container_width=True):
                navigate(page)

    # ======================================
    # PROJECT SCHEMA V3 MANAGER
    # ======================================

    with st.expander("Project Schema V3", expanded=False):
        show_project_schema_manager(
            project,
            allow_writes=False,
        )


def show_scenes(project, data):

    st.subheader("Scene Manager")

    scenes = data["render"].get("scenes", {})

    if not isinstance(scenes, dict) or not scenes:
        st.info("No render manifest scenes found.")
        return

    rows = []

    for key, value in scenes.items():
        if not isinstance(value, dict):
            continue

        rows.append(
            {
                "Scene": key,
                "Status": value.get("status"),
                "Retry": value.get("retry_count"),
                "Engine": value.get("render_engine"),
                "Video exists": value.get("video_exists"),
            }
        )

    st.dataframe(rows, use_container_width=True, hide_index=True)

    # --------------------------------------
    # SELECT SCENE
    # --------------------------------------

    scene_ids = list(scenes.keys())
    saved_scene = st.query_params.get("scene", "")
    choice = st.selectbox(
        "Inspect scene",
        scene_ids,
        index=scene_ids.index(saved_scene) if saved_scene in scene_ids else 0,
        key="inspect_scene_" + project.name,
        on_change=lambda: st.query_params.update(
            scene=st.session_state["inspect_scene_" + project.name]
        ),
    )
    if st.query_params.get("scene") != choice:
        st.query_params["scene"] = choice

    scene = scenes[choice]

    st.json(scene)

    scene_dir = project / "scenes" / choice

    # ======================================
    # SCENE INFORMATION
    # ======================================

    scene_json_file = scene_dir / "scene.json"

    scene_data = {}

    if scene_json_file.is_file():
        try:
            scene_data = json.loads(scene_json_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            scene_data = {}

    if not isinstance(scene_data, dict):
        scene_data = {}

    title = (
        scene_data.get("title")
        or scene_data.get("scene_title")
        or scene_data.get("scene_reference")
        or scene.get("scene_reference")
        or choice
    )

    goal = (
        scene_data.get("scene_goal")
        or scene_data.get("goal")
        or scene.get("scene_goal")
        or ""
    )

    st.markdown("### Scene Information")

    st.write("**Scene:**", choice)
    st.write("**Title:**", title)

    if goal:
        st.write("**Scene Goal:**", goal)

        # RC1-FIX-08B: Edit Scene metadata
        with st.expander("Edit Scene", expanded=False):
            with st.form(f"edit_scene_{project.name}_{choice}"):
                new_title = st.text_input(
                    "Scene Title",
                    value=str(scene_data.get("title", title)),
                )

                new_goal = st.text_area(
                    "Scene Goal",
                    value=str(scene_data.get("scene_goal", goal)),
                )

                save_scene = st.form_submit_button("Save Scene")

            if save_scene:
                if not new_title.strip():
                    st.error("Scene Title is required.")
                else:
                    updated_scene = dict(scene_data)
                    updated_scene["title"] = new_title.strip()
                    updated_scene["scene_goal"] = new_goal.strip()

                    try:
                        tmp = scene_json_file.with_suffix(".tmp")
                        tmp.write_text(
                            json.dumps(
                                updated_scene,
                                ensure_ascii=False,
                                indent=2,
                            ),
                            encoding="utf-8",
                        )
                        tmp.replace(scene_json_file)

                        st.success("Scene information saved.")
                        st.rerun()

                    except OSError as exc:
                        st.error(f"Cannot save scene metadata: {exc}")

    # ======================================
    # NARRATION
    # ======================================

    narration_file = scene_dir / "narration.txt"

    st.markdown("### Narration")

    if narration_file.is_file():
        narration = narration_file.read_text(encoding="utf-8").strip()

        st.info(narration)

    else:
        st.warning("No narration.txt found.")

    # --------------------------------------
    # OMNI PROMPT
    # --------------------------------------

    prompt = scene_dir / "omni_prompt.txt"

    if prompt.is_file():
        with st.expander("Omni Prompt"):
            st.text(prompt.read_text(encoding="utf-8"))

    # --------------------------------------
    # VIDEO PREVIEW
    # --------------------------------------

    st.markdown("### Video Preview")

    video_file = scene_dir / "video.mp4"

    if video_file.is_file():
        try:
            from render_service import probe

            media_info = probe(video_file)

            st.success("Video available")

            col1, col2, col3 = st.columns(3)

            with col1:
                st.metric("Duration", f"{media_info['duration_seconds']}s")

            with col2:
                st.metric("Resolution", f"{media_info['width']}x{media_info['height']}")

            with col3:
                st.metric("Audio", "Yes" if media_info["has_audio"] else "No")

            st.video(video_file.read_bytes(), format="video/mp4")

        except (OSError, ValueError, RuntimeError, KeyError, TypeError) as e:
            st.warning(f"Video exists but is invalid: {e}")

    else:
        st.info("No video rendered for this scene.")

    # QC editor is available only after the selected job is completed.
    from scene_qc_panel import show_scene_qc

    qc_status = str(scene.get("status", "")).lower()
    video_for_qc = scene_dir / "video.mp4"
    if qc_status != "completed":
        st.info(
            f"QC Checklist unavailable: {choice} status is {qc_status or 'unknown'}. Render must be completed first."
        )
    elif not video_for_qc.is_file() or video_for_qc.stat().st_size == 0:
        st.warning(
            "QC Checklist locked: completed job has no usable MP4 file. Inspect render output."
        )
    else:
        try:
            from render_service import probe

            media = probe(video_for_qc)
            if (
                float(media.get("duration_seconds", 0)) <= 0
                or int(media.get("width", 0)) <= 0
                or int(media.get("height", 0)) <= 0
            ):
                raise ValueError("Invalid duration or video dimensions")
        except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
            st.warning(f"QC Checklist locked: MP4 failed FFprobe validation: {exc}")
        else:
            show_scene_qc(project, choice)

    # ======================================
    # VIDEO VERSION MANAGER
    # ======================================

    st.divider()

    qc_status = str(scene.get("status", "")).lower()

    if qc_status == "completed":
        st.markdown("### Video Versions & Post-production QC")

        show_video_versions(project, choice)

    else:
        st.info(
            "Video Version Manager is available "
            "after the scene has completed rendering."
        )


def show_render(data):
    st.subheader("Render Manager")
    render = data["render"]
    metric_row(
        [
            ("Pending", render.get("pending", 0)),
            ("Rendering", render.get("rendering", 0)),
            ("Completed", render.get("completed", 0)),
            ("Failed", render.get("failed", 0)),
        ]
    )
    st.info(
        "MVP is read-only. Use render_videos_v4.py for paid video generation with explicit confirmation."
    )
    with st.expander("Render manifest"):
        st.json(render)


def run_project_qc(project):
    """Project-scoped QC; no interactive CLI or cross-project selection."""
    import math
    import shutil
    from datetime import datetime

    project = project.resolve()
    if project.parent != PROJECTS.resolve() or not project.is_dir():
        raise ValueError("Invalid project path")
    jobs_file = project / "jobs" / "video_jobs.json"
    jobs = read_json(jobs_file)
    if not isinstance(jobs, list) or not jobs:
        raise ValueError("Missing or invalid jobs/video_jobs.json")
    errors, warnings = [], []
    counts = {"completed": 0, "pending": 0, "rendering": 0, "failed": 0}
    durations = {}
    for job in jobs:
        if not isinstance(job, dict):
            errors.append("Invalid job object")
            continue
        ident = str(job.get("job_id", "unknown"))
        status = job.get("status", "pending")
        if status not in counts:
            errors.append(f"{ident}: unexpected status {status}")
        else:
            counts[status] += 1
        if status != "completed":
            continue
        raw = job.get("output_video")
        if not isinstance(raw, str) or not raw:
            errors.append(f"{ident}: missing output_video")
            continue
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = ROOT / candidate
        candidate = candidate.resolve()
        if (project / "scenes").resolve() not in candidate.parents:
            errors.append(f"{ident}: video path outside selected project")
            continue
        if not candidate.is_file():
            errors.append(f"{ident}: video missing")
            continue
        if not shutil.which("ffprobe"):
            errors.append("ffprobe not available on PATH")
            break
        check = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type",
                "-of",
                "json",
                str(candidate),
            ],
            capture_output=True,
            text=True,
            timeout=40,
            check=False,
        )
        if check.returncode:
            errors.append(f"{ident}: invalid MP4")
            continue
        info = json.loads(check.stdout)
        if not any(
            stream.get("codec_type") == "video" for stream in info.get("streams", [])
        ):
            errors.append(f"{ident}: no video stream")
            continue
        duration = float(info.get("format", {}).get("duration") or 0)
        if not math.isfinite(duration) or duration <= 0:
            errors.append(f"{ident}: invalid duration")
            continue
        durations[job.get("scene_number")] = duration
    if counts["completed"] != len(jobs):
        warnings.append("Some jobs are not completed")

    out = project / "output"
    subtitle_files = sorted(
        out.glob("subtitle_report_*.json"),
        key=lambda f: f.stat().st_mtime_ns,
        reverse=True,
    )
    sync_status = "PENDING"
    if subtitle_files:
        subtitle = read_json(subtitle_files[0], {})
        timings = (
            subtitle.get("scene_timings", []) if isinstance(subtitle, dict) else []
        )
        if (
            isinstance(timings, list)
            and len(timings) == len(jobs)
            and len(durations) == len(jobs)
            and all(
                isinstance(item, dict)
                and item.get("duration_source") == "actual"
                and item.get("scene_number") in durations
                and isinstance(item.get("duration_seconds"), (int, float))
                and abs(item["duration_seconds"] - durations[item["scene_number"]])
                <= 0.1
                for item in timings
            )
        ):
            sync_status = "SYNCED"
        else:
            warnings.append("Subtitle duration sync not confirmed")
    else:
        warnings.append("Subtitle report missing")
    health = "ERROR" if errors else "WARNING" if warnings else "HEALTHY"
    report = {
        "project": project.name,
        "generated_at": datetime.now(UTC).isoformat(),
        "report_source": "streamlit_project_qc",
        "scene_count": len(jobs),
        "jobs": len(jobs),
        **counts,
        "health": health,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "duration_sync_status": sync_status,
        "top_fix": None,
    }
    out.mkdir(parents=True, exist_ok=True)
    path = out / (
        "qc_report_web_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".json"
    )
    temp = path.with_suffix(".tmp")
    try:
        temp.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return report, path


def plan_project_fixes(project):
    """Plan metadata-only corrections; never modify videos or other projects."""
    import math
    import shutil

    project = project.resolve()
    if project.parent != PROJECTS.resolve() or not project.is_dir():
        raise ValueError("Invalid selected project")
    jobs_file = project / "jobs" / "video_jobs.json"
    jobs = read_json(jobs_file)
    if not isinstance(jobs, list):
        raise ValueError("Missing or invalid video_jobs.json")
    if not shutil.which("ffprobe"):
        raise RuntimeError("ffprobe not found on PATH")
    fixes = []
    for index, job in enumerate(jobs):
        if not isinstance(job, dict) or job.get("status") != "completed":
            continue
        actual = job.get("actual_duration_seconds")
        if (
            isinstance(actual, (int, float))
            and not isinstance(actual, bool)
            and math.isfinite(actual)
            and actual > 0
        ):
            continue
        raw = job.get("output_video")
        if not isinstance(raw, str) or not raw.strip():
            continue
        path = Path(raw)
        if not path.is_absolute():
            path = ROOT / path
        path = path.resolve()
        if (project / "scenes").resolve() not in path.parents or not path.is_file():
            continue
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=40,
            check=False,
        )
        if result.returncode:
            continue
        info = json.loads(result.stdout)
        if not any(x.get("codec_type") == "video" for x in info.get("streams", [])):
            continue
        duration = float(info.get("format", {}).get("duration") or 0)
        if not math.isfinite(duration) or duration <= 0:
            continue
        planned = job.get("duration_seconds")
        difference = (
            round(duration - planned, 3)
            if isinstance(planned, (int, float))
            and not isinstance(planned, bool)
            and math.isfinite(planned)
            else None
        )
        fixes.append(
            {
                "index": index,
                "job_id": job.get("job_id"),
                "actual_duration_seconds": round(duration, 3),
                "duration_difference_seconds": difference,
            }
        )
    return jobs_file, fixes


def apply_project_fixes(project, expected_fixes):
    """Replan, compare and write atomically with a backup."""
    import shutil
    from datetime import datetime

    jobs_file, fresh = plan_project_fixes(project)
    if not fresh or fresh != expected_fixes:
        raise RuntimeError("Fix plan changed. Refresh preview before applying.")
    jobs = read_json(jobs_file)
    if not isinstance(jobs, list):
        raise ValueError("Invalid jobs data")
    for fix in fresh:
        job = jobs[fix["index"]]
        if job.get("job_id") != fix["job_id"] or job.get("status") != "completed":
            raise RuntimeError("Job changed during fix; cancelled")
        job["actual_duration_seconds"] = fix["actual_duration_seconds"]
        job["duration_difference_seconds"] = fix["duration_difference_seconds"]
    backup = jobs_file.with_name(
        "video_jobs_backup_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".json"
    )
    shutil.copy2(jobs_file, backup)
    temp = jobs_file.with_name(jobs_file.name + ".tmp")
    try:
        temp.write_text(
            json.dumps(jobs, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temp.replace(jobs_file)
    finally:
        temp.unlink(missing_ok=True)
    return backup, len(fresh)


def plan_invalid_video_resets(project):
    """Preview completed jobs whose existing video cannot be read by ffprobe."""
    import shutil

    project = project.resolve()
    if project.parent != PROJECTS.resolve() or not project.is_dir():
        raise ValueError("Invalid selected project")
    if not shutil.which("ffprobe"):
        raise RuntimeError("ffprobe is not available")
    jobs_file = project / "jobs" / "video_jobs.json"
    jobs = read_json(jobs_file)
    if not isinstance(jobs, list):
        raise ValueError("Invalid jobs JSON")
    resets = []
    for index, job in enumerate(jobs):
        if not isinstance(job, dict) or job.get("status") != "completed":
            continue
        raw = job.get("output_video")
        if not isinstance(raw, str) or not raw.strip():
            continue
        video = Path(raw)
        if not video.is_absolute():
            video = ROOT / video
        video = video.resolve()
        if (project / "scenes").resolve() not in video.parents:
            continue
        reason = None
        if not video.is_file():
            reason = "MISSING_VIDEO"
        else:
            result = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration:stream=codec_type",
                    "-of",
                    "json",
                    str(video),
                ],
                capture_output=True,
                text=True,
                timeout=40,
                check=False,
            )
            if result.returncode:
                reason = "INVALID_MP4"
            else:
                try:
                    info = json.loads(result.stdout)
                    duration = float(info.get("format", {}).get("duration") or 0)
                    if duration <= 0 or not any(
                        item.get("codec_type") == "video"
                        for item in info.get("streams", [])
                    ):
                        reason = "INVALID_MP4"
                except (ValueError, TypeError):
                    reason = "INVALID_MP4"
        if reason:
            resets.append(
                {
                    "index": index,
                    "job_id": job.get("job_id"),
                    "reason": reason,
                    "video_path": str(video),
                }
            )
    return jobs_file, resets


def apply_invalid_video_resets(project, expected):
    import shutil
    from datetime import datetime

    jobs_file, current = plan_invalid_video_resets(project)
    if not current or current != expected:
        raise RuntimeError("Reset plan changed. Preview again.")
    jobs = read_json(jobs_file)
    for item in current:
        job = jobs[item["index"]]
        if job.get("job_id") != item["job_id"] or job.get("status") != "completed":
            raise RuntimeError("Job status changed; cancelled")
        job.update(
            status="pending",
            retry_count=0,
            last_error=None,
            started_at=None,
            completed_at=None,
            render_duration_seconds=None,
            actual_duration_seconds=None,
            duration_difference_seconds=None,
            media_info=None,
            interaction_id=None,
        )
        job.pop("imported_at", None)
        job.pop("imported_from", None)
    backup = jobs_file.with_name(
        "video_jobs_backup_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".json"
    )
    shutil.copy2(jobs_file, backup)
    temp = jobs_file.with_name(jobs_file.name + ".tmp")
    try:
        temp.write_text(
            json.dumps(jobs, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        temp.replace(jobs_file)
    finally:
        temp.unlink(missing_ok=True)
    return backup, len(current)


def show_invalid_video_reset(project):
    st.markdown("#### Reset invalid video jobs")
    st.caption(
        "Only completed jobs with missing or invalid MP4 are eligible. Videos are not deleted."
    )
    key = "reset_plan_" + project.name
    if st.button("Preview invalid video jobs", key="preview_reset_" + project.name):
        try:
            _, plan = plan_invalid_video_resets(project)
            st.session_state[key] = plan
        except (
            OSError,
            ValueError,
            RuntimeError,
            json.JSONDecodeError,
            subprocess.TimeoutExpired,
        ) as exc:
            st.error(str(exc))
    plan = st.session_state.get(key)
    if plan is None:
        return
    if not plan:
        st.info("No completed jobs with invalid MP4 found.")
        return
    st.warning(
        f"{len(plan)} jobs will be reset to pending. Existing mock files remain for renderer backup."
    )
    st.dataframe(plan, use_container_width=True, hide_index=True)
    text = st.text_input("Type RESET to confirm", key="reset_confirm_" + project.name)
    if st.button(
        "Reset invalid jobs",
        disabled=text != "RESET",
        key="apply_reset_" + project.name,
    ):
        try:
            backup, count = apply_invalid_video_resets(project, plan)
            st.session_state.pop(key, None)
            st.success(f"Reset {count} jobs. Backup: {backup.name}")
            st.info(
                "Run QC again. Render each pending scene with explicit paid API confirmation."
            )
        except (
            OSError,
            ValueError,
            RuntimeError,
            json.JSONDecodeError,
            subprocess.TimeoutExpired,
        ) as exc:
            st.error("Reset cancelled: " + str(exc))


def show_auto_fix(project):
    st.markdown("#### Multi-Project Auto Fix")
    st.caption(
        "Safe fix: restore missing actual duration metadata from verified MP4 files."
    )
    if st.button("Preview available fixes", key="preview_fix_" + project.name):
        try:
            jobs_file, fixes = plan_project_fixes(project)
            st.session_state["fix_plan_" + project.name] = fixes
        except (
            OSError,
            ValueError,
            RuntimeError,
            json.JSONDecodeError,
            subprocess.TimeoutExpired,
        ) as exc:
            st.error(str(exc))
    fixes = st.session_state.get("fix_plan_" + project.name)
    if fixes is None:
        return
    if not fixes:
        st.success("No supported metadata fixes needed for this project.")
        return
    st.dataframe(fixes, use_container_width=True, hide_index=True)
    st.warning("Only video_jobs.json will be modified. A backup is created first.")
    approval = st.text_input(
        "Type FIX to confirm changes", key="fix_confirm_" + project.name
    )
    if st.button(
        "Apply Auto Fix", disabled=approval != "FIX", key="apply_fix_" + project.name
    ):
        try:
            backup, count = apply_project_fixes(project, fixes)
            st.success(f"Updated {count} jobs. Backup: {backup.name}")
            st.session_state.pop("fix_plan_" + project.name, None)
            st.info("Run QC again to update the quality report.")
        except (
            OSError,
            ValueError,
            RuntimeError,
            json.JSONDecodeError,
            subprocess.TimeoutExpired,
        ) as exc:
            st.error("Auto Fix cancelled: " + str(exc))


def quality_actions(project, qc):
    st.markdown("#### Backend actions")
    st.caption(
        "Project-scoped Web QC checks jobs, MP4 validity and subtitle timing. It does not replace all checks in qc_report.py or call Gemini."
    )
    confirm = st.checkbox(
        "Run QC for " + project.name, key="qc_confirm_" + project.name
    )
    if st.button("Run QC", disabled=not confirm, use_container_width=True):
        try:
            with st.spinner("Checking project video jobs and subtitle timing..."):
                report, path = run_project_qc(project)
            st.session_state["qc_result_" + project.name] = (report, str(path))
            st.success("QC saved: " + path.name)
        except (
            OSError,
            ValueError,
            RuntimeError,
            json.JSONDecodeError,
            subprocess.TimeoutExpired,
        ) as exc:
            st.error("QC failed: " + str(exc))
    previous = st.session_state.get("qc_result_" + project.name)
    if previous:
        st.write("Latest Web QC result:")
        st.json(previous[0])
        if st.button("Reload dashboard data", key="reload_qc_" + project.name):
            st.rerun()
    show_auto_fix(project)
    show_invalid_video_reset(project)
    st.caption(
        "Other Suggested Fix scripts remain disabled until they support --project."
    )


def show_quality(project, data):
    st.subheader("Quality Center")
    qc = data["qc"]
    metric_row(
        [
            ("Health", qc.get("health", "UNKNOWN")),
            ("Errors", qc.get("error_count", 0)),
            ("Warnings", qc.get("warning_count", 0)),
            ("Duration sync", qc.get("duration_sync_status", "UNKNOWN")),
        ]
    )
    if qc.get("top_fix"):
        st.warning(f"Suggested fix: {qc['top_fix']}")
    for key in ("errors", "warnings"):
        with st.expander(key.title(), expanded=bool(qc.get(key))):
            for issue in qc.get(key, []):
                st.write(str(issue))
    with st.expander("Final Movie QC"):
        st.json(data["final_qc"])
    quality_actions(project, qc)


def show_movie(project, data):
    st.subheader("Movie Studio")
    # RC1-FIX-06: Dynamic Movie Source Selection
    scenes_dir = project / "scenes"

    scene_ids = sorted(
        p.name for p in scenes_dir.glob("scene_[0-9][0-9][0-9]") if p.is_dir()
    )

    if not scene_ids:
        st.info("No scenes available for movie source selection.")

    else:
        scene_id = st.selectbox(
            "Select scene for movie source",
            scene_ids,
            key="movie_source_scene_" + project.name,
        )

        st.markdown(f"### Movie source selection | {scene_id}")

        repaired = scenes_dir / scene_id / "video_repaired.mp4"

        override_file = project / "output" / "movie_scene_overrides.json"

        try:
            existing = (
                json.loads(override_file.read_text(encoding="utf-8-sig"))
                if override_file.exists()
                else {}
            )

            if not isinstance(existing, dict):
                raise ValueError("Invalid movie overrides")

        except (OSError, ValueError) as exc:
            st.error(f"Cannot load movie source selection: {exc}")
            existing = {}

        selected = st.checkbox(
            f"Use repaired video for {scene_id} in final movie",
            value=existing.get(scene_id) == "video_repaired.mp4",
            key=f"movie_repaired_{project.name}_{scene_id}",
            disabled=not repaired.is_file(),
        )

        if repaired.is_file():
            st.caption("Original Gemini video.mp4 remains unchanged.")
        else:
            st.warning("video_repaired.mp4 not found; original will be used.")

        if st.button(
            "Save movie source selection",
            key="save_movie_source_" + project.name,
        ):
            try:
                from merge_videos import probe as movie_probe

                if selected:
                    movie_probe(repaired)

                updated = dict(existing)

                if selected:
                    updated[scene_id] = "video_repaired.mp4"
                else:
                    updated.pop(scene_id, None)

                override_file.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                tmp = override_file.with_suffix(".tmp")

                tmp.write_text(
                    json.dumps(updated, indent=2),
                    encoding="utf-8",
                )

                tmp.replace(override_file)

                st.success("Movie source selection saved. No merge started.")

            except Exception as exc:
                st.error(f"Cannot save movie selection: {exc}")

    movie = data["movie"]
    if movie.is_file():
        st.video(str(movie))
        st.caption(f"Video: {movie.name}")
    else:
        st.info("movie_complete.mp4 not found.")
    out = project / "output"
    options = [p for p in (out / "movie_aligned.srt", out / "movie.srt") if p.is_file()]
    if options:
        selected = st.selectbox("Subtitle file", options, format_func=lambda p: p.name)
        st.download_button(
            "Download subtitles",
            selected.read_bytes(),
            selected.name,
            mime="text/plain",
        )
        with st.expander("Subtitle preview"):
            st.text(selected.read_text(encoding="utf-8-sig")[:6000])
    st.info(
        "Video merging and subtitle burning are performed by the existing Python backend scripts."
    )


def show_publish(data):
    st.subheader("Publish Center")
    metric_row(
        [
            ("Status", data["status"]),
            ("Video Integrity", "PASS" if data["approval_valid"] else "NOT APPROVED"),
            ("QC Freshness", "PASS" if data["qc_fresh"] else "NOT READY"),
        ]
    )
    if data["approval"]:
        st.write("Reviewer:", data["approval"].get("reviewer", "N/A"))
        st.write("Approved at:", data["approval"].get("approved_at", "N/A"))
    if data["history"]:
        st.dataframe(
            [
                {
                    "Date": item.get("recorded_at"),
                    "Platform": item.get("platform"),
                    "Reference": item.get("publication_reference"),
                    "By": item.get("recorded_by"),
                }
                for item in data["history"]
                if isinstance(item, dict)
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No publication records yet.")
    st.caption(
        "PUBLISHED is based on user-recorded history, not an external platform verification."
    )


def select_project_from_card(selected):
    # Callback executes before widgets are instantiated on the next rerun.
    st.session_state["pending_project_from_card"] = selected
    # Persist immediately so F5 also restores a card-based selection.
    temp = PROJECT_SELECTION_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps({"project": selected.name}), encoding="utf-8")
    temp.replace(PROJECT_SELECTION_FILE)


def show_create_test_project():
    st.subheader("Create Project")
    st.info("Create one pending scene locally. No Gemini API call or mock MP4.")
    with st.form("create_test_project_form"):
        name = st.text_input(
            "Project directory name",
            value="",
            placeholder="e.g. my_video_project",
        )

        topic = st.text_input(
            "Topic",
            value="",
            placeholder="Enter your video topic",
        )

        description = st.text_area(
            "Description",
            value="",
            placeholder="Describe your video project",
        )
        language = st.selectbox("Language", ["English", "Vietnamese"])
        prompt = st.text_area("Omni prompt (optional)")
        narration = st.text_area("Narration (optional)")
        submitted = st.form_submit_button("Create Project")
    if submitted:
        try:
            if not name.strip():
                raise ValueError("Project directory name is required.")

            if not topic.strip():
                raise ValueError("Topic is required.")

            created = create_test_project(
                name=name.strip(),
                topic=topic.strip(),
                description=description.strip(),
                language=language,
                prompt=prompt.strip() or None,
                narration=narration.strip() or None,
            )
            created = create_test_project(
                name=name.strip(),
                topic=topic.strip(),
                description=description.strip(),
                language=language,
                prompt=prompt.strip() or None,
                narration=narration.strip() or None,
            )
            st.session_state["pending_project_from_card"] = created
            st.session_state["project_creation_notice"] = created.name
            st.rerun()
        except FileExistsError:
            st.error("Project already exists. Choose another name.")
        except (OSError, ValueError, TypeError) as exc:
            st.error(f"Project creation failed: {exc}")


PAGE_SELECTION_FILE = ROOT / ".selected_page.json"


def load_selected_page(valid_pages):
    try:
        value = json.loads(PAGE_SELECTION_FILE.read_text(encoding="utf-8")).get("page")
        return value if value in valid_pages else "Dashboard"
    except (OSError, ValueError, AttributeError):
        return "Dashboard"


def save_selected_page(page):
    temp = PAGE_SELECTION_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps({"page": page}), encoding="utf-8")
    temp.replace(PAGE_SELECTION_FILE)


def get_project_title(project):
    metadata_file = project / "project.json"

    try:
        metadata = json.loads(metadata_file.read_text(encoding="utf-8-sig"))
        if isinstance(metadata, dict):
            title = metadata.get("title")
            if isinstance(title, str) and title.strip():
                return title.strip()
    except (OSError, ValueError):
        pass

    return project.name


def show_active_project_header(project, page):
    from html import escape

    if page != "Dashboard":
        st.markdown(
            '<div class="hero-panel"><div class="hero-eyebrow">ACTIVE PROJECT</div>'
            f'<div class="hero-title">{escape(get_project_title(project))}</div>'
            f'<div class="hero-sub">{escape(page)}</div></div>',
            unsafe_allow_html=True,
        )


def show_edit_project(project):
    st.subheader("Edit Project")

    metadata_file = project / "project.json"

    if not metadata_file.is_file():
        st.info("Project metadata is unavailable. Editing requires project.json.")
        return

    try:
        metadata = json.loads(metadata_file.read_text(encoding="utf-8-sig"))
        if not isinstance(metadata, dict):
            raise ValueError("Invalid project metadata")
    except (OSError, ValueError) as exc:
        st.error(f"Cannot load project metadata: {exc}")
        return

    with st.form("edit_project_" + project.name):
        title = st.text_input(
            "Project Title",
            value=str(metadata.get("title", "")),
        )

        topic = st.text_input(
            "Topic",
            value=str(metadata.get("topic", "")),
        )

        description = st.text_area(
            "Description",
            value=str(metadata.get("description", "")),
        )

        submitted = st.form_submit_button("Save Project")

    if submitted:
        if not title.strip() or not topic.strip():
            st.error("Project Title and Topic are required.")
            return

        updated = dict(metadata)
        updated["title"] = title.strip()
        updated["topic"] = topic.strip()
        updated["description"] = description.strip()

        try:
            tmp = metadata_file.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(updated, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp.replace(metadata_file)

            st.success("Project information saved.")

            st.rerun()

        except OSError as exc:
            st.error(f"Cannot save project metadata: {exc}")


def main():
    st.markdown("### AI Video Director")
    st.caption("Create Long Video | Project Control Center")
    projects = projects_list()
    if not projects:
        st.warning("No projects found yet. Create a project below.")
        show_create_test_project()
        return
    states = [(p, state(p)) for p in projects]
    created_notice = st.session_state.pop("project_creation_notice", None)
    if created_notice:
        st.success(f"Created {created_notice} | scene_001 pending | Gemini calls: 0")
    with st.sidebar:
        st.markdown(
            """
    <div style="
        text-align:center;
        margin-top:8px;
        margin-bottom:22px;
    ">
        <span class="hero-title" style="
            font-size:22px;
            font-weight:800;
        ">
            Navigation
        </span>
    </div>
    """,
            unsafe_allow_html=True,
        )
        groups = {
            "WORKSPACE": ["Dashboard", "Create Project", "Scene Manager"],
            "PRODUCTION": ["Render Manager", "Quality Center", "Movie Studio"],
            "PUBLISHING": ["Publish Center"],
        }
        pages = [page for group in groups.values() for page in group]
        if st.session_state.get("page") not in pages:
            st.session_state["page"] = load_selected_page(pages)
        for group_name, group_pages in groups.items():
            # st.caption(group_name)
            st.markdown(
                f'<span class="hero-title" style="font-size:16px;">{group_name}</span>',
                unsafe_allow_html=True,
            )
            for item in group_pages:
                is_active = st.session_state["page"] == item
                label = ("> " if is_active else "  ") + item
                if st.button(
                    label,
                    key="nav_" + item,
                    use_container_width=True,
                    type="primary" if is_active else "secondary",
                ):
                    st.session_state["page"] = item
                    save_selected_page(item)
                    st.rerun()
        page = st.session_state["page"]

        st.divider()

        pending = st.session_state.pop("pending_project_from_card", None)

        if pending is not None and pending in projects:
            st.session_state["smart_project"] = pending
            st.session_state["sync_project_from_card"] = True
            save_selected_project()

        if "smart_project" not in st.session_state:
            saved_name = load_selected_project()

            saved_project = next((p for p in projects if p.name == saved_name), None)

            if saved_project is not None:
                st.session_state["smart_project"] = saved_project

        project = smart_project_selector(
            projects, key="smart_project", on_change=save_selected_project
        )

        if st.button("Refresh data", use_container_width=True):
            st.rerun()
    data = next(s for p, s in states if p == project)

    show_active_project_header(project, page)

    # ======================================
    # V3.0-B6: PLANNING STUDIO
    # ======================================

    if page == "Dashboard":
        with st.expander("Planning Studio V3", expanded=False):
            show_planning_studio(
                project,
                allow_writes=False,
            )

    # ======================================
    # EXISTING PAGE ROUTING
    # ======================================

    if page == "Dashboard":
        metric_row(
            [
                ("Projects", len(states)),
                ("Published", sum(s["status"] == "PUBLISHED" for _, s in states)),
                ("Ready", sum(s["status"] == "READY_FOR_PUBLISH" for _, s in states)),
                ("Not Ready", sum(s["status"] == "NOT_READY" for _, s in states)),
            ]
        )
        show_project_overview(project, data)

        st.divider()

        show_project_cards(
            projects, selected_project=project, on_select=select_project_from_card
        )

        show_project_information_v2(project)

        show_edit_project(project)

        st.divider()

        st.subheader("All projects")

        st.markdown(
            '<div class="section-title">All projects</div>', unsafe_allow_html=True
        )
        st.dataframe(
            [
                {
                    "Project": p.name,
                    "Status": s["status"],
                    "Completed": s["render"].get("completed", 0),
                    "Total": s["render"].get("scene_count", 0),
                    "QC": s["qc"].get("health", "UNKNOWN"),
                }
                for p, s in states
            ],
            use_container_width=True,
            hide_index=True,
        )
    elif page == "Create Project":
        show_create_test_project()
    elif page == "Scene Manager":
        show_scenes(project, data)
    elif page == "Render Manager":
        show_render(data)

        st.divider()

        render_one_scene_panel(project)
        st.divider()
        show_batch_render(project)
    elif page == "Quality Center":
        show_quality(project, data)
        st.divider()

        scene_count = len(
            [p for p in (project / "scenes").glob("scene_*") if p.is_dir()]
        )

        show_qc_summary(project, scene_count=scene_count)

    elif page == "Movie Studio":
        show_movie(project, data)
    elif page == "Publish Center":
        show_publish(data)


if __name__ == "__main__":
    main()
