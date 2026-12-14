"""Scene QC viewer/editor. Does not alter video or render jobs."""
# 2. Chức năng mới
# ✅ Chỉnh sửa trạng thái từng mục QC.
# ✅ Nhập nhận xét cho từng lỗi.
# ✅ Chỉnh sửa Overall QC.
# ✅ Lưu checklist vào JSON.
# ✅ Sao lưu checklist cũ trước khi ghi đè.
# ✅ Không thay đổi MP4 hoặc trạng thái render.
# ✅ Không gọi Gemini API.
# 3. Các trạng thái QC
# Từng hạng mục:
# NOT_CHECKED
# PASS
# FAIL
# PASS_USER_REVIEWED
# NEEDS_REVIEW
# Overall QC:
# NOT_REVIEWED
# PASS
# NEEDS_POSTPRODUCTION_REVIEW
# FAIL
# Hệ thống không cho đánh dấu Overall QC là PASS nếu vẫn có mục FAIL hoặc NEEDS_REVIEW.

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import streamlit as st

STATUSES = ["NOT_CHECKED", "PASS", "FAIL", "PASS_USER_REVIEWED", "NEEDS_REVIEW"]
OVERALL = ["NOT_REVIEWED", "PASS", "NEEDS_POSTPRODUCTION_REVIEW", "FAIL"]
DEFAULT_CHECKS = (
    "mp4_validation",
    "narration",
    "on_screen_text",
    "visual_quality",
    "audio_quality",
)


def show_scene_qc(project, scene_id):
    project = Path(project)
    st.markdown("### QC Checklist")
    if (
        not isinstance(scene_id, str)
        or not scene_id.startswith("scene_")
        or not scene_id[6:].isdigit()
    ):
        st.error("Invalid scene identifier")
        return
    path = project / "scenes" / scene_id / "qc_checklist.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        if not isinstance(data, dict):
            raise ValueError("QC checklist must be a JSON object")
    except (OSError, ValueError) as exc:
        st.error(f"Cannot load QC checklist: {exc}")
        return
    if data and (data.get("project") != project.name or data.get("scene") != scene_id):
        st.error("Checklist belongs to a different project or scene")
        return
    checks = data.get("checks") or {}
    if not isinstance(checks, dict):
        st.error("Invalid checks structure")
        return
    names = list(dict.fromkeys([*DEFAULT_CHECKS, *checks.keys()]))
    st.caption(
        "Edit review statuses and notes. Video, jobs and render manifest are unchanged."
    )
    with st.form(f"qc_editor_{project.name}_{scene_id}"):
        overall = st.selectbox(
            "Overall QC",
            OVERALL,
            index=OVERALL.index(data.get("overall_qc"))
            if data.get("overall_qc") in OVERALL
            else 0,
        )
        edits = {}
        for name in names:
            old = checks.get(name) if isinstance(checks.get(name), dict) else {}
            st.markdown(f"**{name.replace('_', ' ').title()}**")
            a, b = st.columns([1, 2])
            status = a.selectbox(
                "Status",
                STATUSES,
                index=STATUSES.index(old.get("status"))
                if old.get("status") in STATUSES
                else 0,
                key=f"qc_status_{project.name}_{scene_id}_{name}",
            )
            note = b.text_input(
                "Notes",
                value=str(old.get("description", "")),
                key=f"qc_note_{project.name}_{scene_id}_{name}",
            )
            edits[name] = dict(old, status=status, description=note)
        action = st.text_area(
            "Recommended action", value=str(data.get("recommended_action", ""))
        )
        saved = st.form_submit_button("Save QC Checklist", type="primary")
    if saved:
        if overall == "PASS" and any(
            v["status"] in ("FAIL", "NEEDS_REVIEW") for v in edits.values()
        ):
            st.error("Cannot mark overall PASS while a check is FAIL or NEEDS_REVIEW.")
            return
        result = dict(
            data,
            project=project.name,
            scene=scene_id,
            checks=edits,
            overall_qc=overall,
            recommended_action=action,
            updated_at=datetime.now(UTC).isoformat(),
        )
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                backup = path.with_name("qc_checklist.backup.json")
                backup.write_bytes(path.read_bytes())
            temp = path.with_suffix(".tmp")
            temp.write_text(
                json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            os.replace(temp, path)
            st.success("QC checklist saved. Rendered MP4 remains unchanged.")
        except OSError as exc:
            st.error(f"Cannot save QC checklist: {exc}")
