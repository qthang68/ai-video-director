"""Strict read-only merge preflight for selected video versions."""

# Module kiểm tra điều kiện trước khi ghép.
# ✅ 2. Chức năng đã triển khai
# Chức năng	Trạng thái
# Đọc phiên bản video được chọn	✅
# Hỗ trợ tên MP4 khác nhau	✅
# Kiểm tra FFprobe	✅
# Kiểm tra Version-specific QC	✅
# Kiểm tra Overall QC	✅
# Kiểm tra phê duyệt bản hậu kỳ	✅
# Kiểm tra Subtitle Report	✅
# 🛡️ 3. Điều kiện Merge Ready
# Mỗi scene phải đạt:
# Render Status: completed.
# MP4 hợp lệ.
# Narration QC: PASS.
# Visual QC: PASS.
# On-screen Text QC: PASS.
# Audio QC: PASS.
# MP4 Validation QC: PASS.
# Overall QC: PASS.
# Phiên bản hậu kỳ được phê duyệt.
# Nếu không đạt, Preflight trả về lỗi và không thực hiện Merge.
from pathlib import Path

from merge_videos import validate
from video_version_manager import CHECKS, selected, version_qc


def check(project, expected=10):
    project = Path(project).resolve()
    videos, subtitle, report, errors = validate(project)
    if len(videos) != expected:
        errors.append(f"Expected {expected} validated scenes, got {len(videos)}")
    rows = []
    for _, scene, path, media in videos:
        name = selected(project, scene)
        qc = version_qc(project, scene, name)
        checks = qc.get("checks", {})
        bad = [
            k
            for k in CHECKS
            if not isinstance(checks.get(k), dict)
            or checks[k].get("status") not in ("PASS", "PASS_USER_REVIEWED")
        ]
        approved = name == "video.mp4" or qc.get("approved_for_merge") is True
        if qc.get("overall_qc") != "PASS" or bad or not approved:
            errors.append(f"{scene}/{name}: QC not approved; missing checks: {bad}")
        rows.append(
            {
                "scene": scene,
                "source": str(path),
                "qc": qc.get("overall_qc", "NOT_REVIEWED"),
                "approved": approved,
            }
        )
    return {
        "ready": not errors,
        "sources": rows,
        "errors": errors,
        "subtitle": str(subtitle) if subtitle else None,
    }
