"""QC Summary Dashboard v3: read-only merge readiness for 10 scenes."""

"""Read-only 10-scene QC summary for Streamlit. No API calls."""
# 2. Các chức năng
# Dashboard hiển thị bốn chỉ số:
# ✅ PASS: Scene đã đạt QC.
# ⚠️ REVIEW: Scene cần kiểm tra hoặc hậu kỳ.
# ❌ FAIL: Scene không đạt QC.
# ⏳ NOT REVIEWED: Scene chưa được đánh giá.
# Bên dưới là danh sách 10 scene, gồm trạng thái QC, lỗi phát hiện và hướng xử lý.
# 1. Các trạng thái QC mới
# Trạng thái	Ý nghĩa
# ✅ PASS	Video đã được duyệt QC
# ⚠️ REVIEW	Cần kiểm tra hoặc hậu kỳ
# ❌ FAIL	Không đạt QC
# 🔵 NOT_REVIEWED	Đã có video nhưng chưa duyệt QC
# ⏳ NOT_RENDERED	Chưa có video
# 2. Nguồn dữ liệu
# Dashboard đọc đồng thời:
# video_jobs.json: Trạng thái render.
# video.mp4: Kiểm tra file tồn tại và có dữ liệu.
# qc_checklist.json: Kết quả đánh giá chất lượng.
# Lưu ý: Bản này kiểm tra sự tồn tại và kích thước MP4, chưa xác thực codec hoặc thời lượng bằng FFprobe.


import json
from pathlib import Path

import streamlit as st

from render_service import probe
from video_version_manager import selected, version_qc

REVIEW = {"NEEDS_POSTPRODUCTION_REVIEW", "NEEDS_REVIEW"}


def collect_qc(project, scene_count=10):
    root = Path(project)
    jobs_file = root / "jobs" / "video_jobs.json"
    jobs = (
        json.loads(jobs_file.read_text(encoding="utf-8")) if jobs_file.exists() else []
    )
    if not isinstance(jobs, list):
        raise ValueError("video_jobs.json must be a list")
    jobs_by_id = {
        j["job_id"]: j
        for j in jobs
        if isinstance(j, dict) and isinstance(j.get("job_id"), str)
    }
    overrides_file = root / "output" / "movie_scene_overrides.json"
    overrides = (
        json.loads(overrides_file.read_text(encoding="utf-8"))
        if overrides_file.exists()
        else {}
    )
    if not isinstance(overrides, dict):
        raise ValueError("Invalid movie overrides")
    rows = []
    for i in range(1, scene_count + 1):
        sid = f"scene_{i:03d}"
        job = jobs_by_id.get(sid, {})
        status = str(job.get("status", "unknown"))
        filename = selected(root, sid)
        if filename not in ("video.mp4", "video_repaired.mp4"):
            filename = "INVALID_OVERRIDE"
        video = root / "scenes" / sid / filename
        media = None
        error = ""
        if video.is_file():
            try:
                media = probe(video)
                if (
                    float(media.get("duration_seconds", 0)) <= 0
                    or int(media.get("width", 0)) <= 0
                ):
                    raise ValueError("Invalid duration or dimensions")
            except (OSError, ValueError, RuntimeError, TypeError) as exc:
                error = str(exc)
        qc_file = root / "scenes" / sid / "qc_checklist.json"
        qc = {}
        if qc_file.is_file():
            try:
                qc = json.loads(qc_file.read_text(encoding="utf-8"))
                if (
                    not isinstance(qc, dict)
                    or qc.get("scene") != sid
                    or qc.get("project") != root.name
                ):
                    raise ValueError("QC checklist mismatch")
            except (OSError, ValueError) as exc:
                error = f"QC: {exc}"
                qc = {}
        active_qc = version_qc(root, sid, filename)
        checks = (
            active_qc.get("checks", {})
            if isinstance(active_qc.get("checks", {}), dict)
            else {}
        )

        def check(name):
            item = checks.get(name, {})
            return (
                item.get("status", "NOT_CHECKED")
                if isinstance(item, dict)
                else "NOT_CHECKED"
            )

        narration = check("narration")
        visual = check("visual_quality")
        text = check("on_screen_text")
        mp4_qc = check("mp4_validation")
        audio_qc = check("audio_quality")

        overall = (
            active_qc.get("overall_qc", "NOT_REVIEWED") if media else "NOT_RENDERED"
        )
        ready = (
            status == "completed"
            and media is not None
            and not error
            and overall == "PASS"
            and narration in ("PASS", "PASS_USER_REVIEWED")
            and visual in ("PASS", "PASS_USER_REVIEWED")
            and text in ("PASS", "PASS_USER_REVIEWED")
            and mp4_qc in ("PASS", "PASS_USER_REVIEWED")
            and audio_qc in ("PASS", "PASS_USER_REVIEWED")
            and (filename == "video.mp4" or active_qc.get("approved_for_merge") is True)
        )
        rows.append(
            {
                "Scene": sid,
                "Render": status,
                "Video Source": filename,
                "MP4": "VALID"
                if media
                else ("INVALID" if video.exists() else "MISSING"),
                "Duration": round(float(media["duration_seconds"]), 3)
                if media
                else None,
                "Narration QC": narration,
                "Visual QC": visual,
                "Text Artifact": text,
                "Overall QC": overall,
                "Merge Ready": "YES" if ready else "NO",
                "Issue": error,
                "_path": video,
                "_media": media,
                "_qc": qc,
            }
        )
    return rows


def show_qc_summary(project, scene_count=10):
    st.subheader("QC Summary Dashboard v3 | Merge Readiness")
    if st.button("Refresh QC Summary", key="qc_v3_refresh_" + Path(project).name):
        st.rerun()
    try:
        rows = collect_qc(project, scene_count)
    except (OSError, ValueError) as exc:
        st.error(f"Cannot load QC summary: {exc}")
        return
    ready = sum(r["Merge Ready"] == "YES" for r in rows)
    cols = st.columns(3)
    cols[0].metric("Merge Ready", f"{ready}/{len(rows)}")
    cols[1].metric("Needs Attention", len(rows) - ready)
    cols[2].metric("Videos Valid", sum(r["MP4"] == "VALID" for r in rows))
    st.dataframe(
        [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows],
        hide_index=True,
        use_container_width=True,
    )
    chosen = st.selectbox(
        "Inspect scene for merge",
        range(len(rows)),
        format_func=lambda i: rows[i]["Scene"],
        key="qc_v3_scene_" + Path(project).name,
    )
    row = rows[chosen]
    if row["_media"]:
        st.json(row["_media"])
        st.video(row["_path"].read_bytes(), format="video/mp4")
    else:
        st.warning("No validated video for this scene.")
    narration_file = Path(project) / "scenes" / row["Scene"] / "narration.txt"
    if narration_file.is_file():
        st.text_area(
            "Narration script",
            narration_file.read_text(encoding="utf-8"),
            disabled=True,
        )
    st.json(row["_qc"] if row["_qc"] else {"notice": "No QC checklist saved"})
    if ready != len(rows):
        st.warning("Merge QC approval incomplete. Review NO rows before final export.")
    st.caption(
        "Read-only QC gate. Does not modify render status, original videos, or Gemini requests."
    )
