"""AI Video Director - Streamlit Control Center MVP.
Run from project root: streamlit run streamlit_app.py
Read-only first release: no paid API calls or backend mutations.
"""

# Những chức năng đã bổ sung
# Trong Quality Center:
# Nút Run QC.
# Nút Run Suggested Fix.
# Xác nhận trước khi thực thi.
# Danh sách script được phép chạy.
# Hiển thị kết quả và lỗi từ backend.
# Giới hạn thời gian chạy script.
# Các chức năng Dashboard, Scene Manager, Movie Studio và Publish Center vẫn được giữ nguyên.
# 2. Một giới hạn cần xử lý
# Project của bạn hiện có 2 dự án.
# Trong khi đó, các script CLI cũ vẫn yêu cầu chọn project bằng input().
# Vì vậy, bản v2.2 hiện chặn thực thi tự động khi có nhiều project, nhằm tránh chạy nhầm script trên dự án khác.
# Đây là biện pháp an toàn có chủ đích.

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects"

st.set_page_config(page_title="AI Video Director", page_icon="🎬", layout="wide")


# Dashboard v2 visual system. All styles are scoped to Streamlit components.
st.markdown(
    """
<style>
.block-container {max-width: 1380px; padding-top: 2rem; padding-bottom: 1.5rem;}
[data-testid="stSidebar"] {background: #111827; min-width: 220px; max-width: 260px;}
[data-testid="stSidebar"] > div:first-child {width: 240px; min-width: 220px;}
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
        f'<div class="hero-title">{escape(project.name)}</div>'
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


def show_scenes(project, data):
    st.subheader("Scene Manager")
    scenes = data["render"].get("scenes", {})
    if not isinstance(scenes, dict) or not scenes:
        st.info("No render manifest scenes found.")
        return
    rows = [
        {
            "Scene": key,
            "Status": value.get("status"),
            "Retry": value.get("retry_count"),
            "Engine": value.get("render_engine"),
            "Video exists": value.get("video_exists"),
        }
        for key, value in scenes.items()
        if isinstance(value, dict)
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)
    choice = st.selectbox("Inspect scene", list(scenes))
    scene = scenes[choice]
    st.json(scene)
    prompt = project / "scenes" / choice / "omni_prompt.txt"
    if prompt.is_file():
        with st.expander("Omni prompt"):
            st.text(prompt.read_text(encoding="utf-8"))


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


# Explicit allowlist: never execute a command supplied by a QC report.
SAFE_FIXES = {
    "Run prepare_omni_prompts.py": "prepare_omni_prompts.py",
    "Run subtitles.py": "subtitles.py",
    "Run voiceover.py": "voiceover.py",
    "Run movie_builder.py": "movie_builder.py",
    "Run generate_video_jobs.py": "generate_video_jobs.py",
    "Run split_scenes.py": "split_scenes.py",
}


def execute_script(script_name, project, timeout=180):
    script = ROOT / script_name
    if not script.is_file():
        return False, f"Missing script: {script_name}"
    # Existing CLI scripts select a project interactively. Use its listed
    # project number; do not guess the order when multiple projects exist.
    # This UI deliberately only supports a single-project workspace until
    # the CLI scripts expose explicit --project arguments.
    projects = projects_list()
    if len(projects) != 1 or projects[0] != project:
        return False, (
            "Action blocked: current CLI scripts do not accept a "
            "verified --project argument. Run the script in PowerShell "
            "and select the correct project, or refactor the CLI first."
        )
    try:
        result = subprocess.run(
            [sys.executable, str(script)],
            input="1\nn\nn\n",
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        log = (result.stdout or "") + "\n" + (result.stderr or "")
        return result.returncode == 0, log[-12000:]
    except subprocess.TimeoutExpired:
        return False, f"{script_name} exceeded the {timeout}s limit."
    except OSError as exc:
        return False, str(exc)


def quality_actions(project, qc):
    st.markdown("#### Backend actions")
    st.caption("Scripts may change project files. Only allowlisted actions can run.")
    st.info(
        "Multi-project CLI selection is not safe to automate yet. "
        "Actions remain disabled until backend scripts accept explicit project IDs."
    )
    selected_fix = qc.get("top_fix")
    script_name = SAFE_FIXES.get(selected_fix)
    confirmation = st.checkbox(
        "I understand these actions may modify project files",
        key="action_confirm_" + project.name,
    )
    first, second = st.columns(2)
    with first:
        if st.button("Run QC", disabled=not confirmation, use_container_width=True):
            with st.spinner("Running QC..."):
                ok, log = execute_script("qc_report.py", project, timeout=180)
            st.session_state["action_log"] = log
            st.session_state["action_ok"] = ok
    with second:
        if st.button(
            "Run suggested fix",
            disabled=not confirmation or not script_name,
            use_container_width=True,
        ):
            with st.spinner("Running approved fix..."):
                ok, log = execute_script(script_name, project, timeout=300)
            st.session_state["action_log"] = log
            st.session_state["action_ok"] = ok
    if selected_fix and not script_name:
        st.warning(
            "Suggested fix is not in the safe script allowlist: " + str(selected_fix)
        )
    if "action_log" in st.session_state:
        if st.session_state.get("action_ok"):
            st.success(
                "Action finished successfully. Use Refresh data to reload reports."
            )
        else:
            st.warning("Action was blocked or failed. Review details below.")
        st.code(st.session_state["action_log"], language="text")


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


def main():
    st.markdown("### AI Video Director")
    st.caption("Create Long Video | Project Control Center")
    projects = projects_list()
    if not projects:
        st.warning(
            "No projects found. Place this file in the ai-video-director project root."
        )
        return
    states = [(p, state(p)) for p in projects]
    with st.sidebar:
        st.header("Navigation")
        groups = {
            "WORKSPACE": ["Dashboard", "Create Project", "Scene Manager"],
            "PRODUCTION": ["Render Manager", "Quality Center", "Movie Studio"],
            "PUBLISHING": ["Publish Center"],
        }
        pages = [page for group in groups.values() for page in group]
        if st.session_state.get("page") not in pages:
            st.session_state["page"] = "Dashboard"
        for group_name, group_pages in groups.items():
            st.caption(group_name)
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
                    st.rerun()
        page = st.session_state["page"]
        st.divider()
        project = st.selectbox("Project", projects, format_func=lambda p: p.name)
        if st.button("Refresh data", use_container_width=True):
            st.rerun()
    data = next(s for p, s in states if p == project)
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
        st.subheader("Create Project")
        st.info(
            "Project creation remains in video_agent.py for this read-only MVP. UI workflow comes next."
        )
    elif page == "Scene Manager":
        show_scenes(project, data)
    elif page == "Render Manager":
        show_render(data)
    elif page == "Quality Center":
        show_quality(project, data)
    elif page == "Movie Studio":
        show_movie(project, data)
    elif page == "Publish Center":
        show_publish(data)


if __name__ == "__main__":
    main()
