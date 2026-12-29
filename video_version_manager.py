"""Safe per-scene video version discovery, selection and QC. No render calls."""
# 2. Chức năng đã xây dựng
# ✅ Tự phát hiện các file .mp4 trong thư mục scene.
# ✅ Hỗ trợ tên phiên bản khác nhau.
# ✅ Video Preview và FFprobe.
# ✅ QC riêng cho từng phiên bản.
# ✅ Lưu lựa chọn vào movie_scene_overrides.json.
# ✅ Không tự động kế thừa QC PASS từ video gốc.
# ✅ Không gọi Gemini API.

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

VALID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*\.mp4$", re.IGNORECASE)
CHECKS = (
    "mp4_validation",
    "narration",
    "on_screen_text",
    "visual_quality",
    "audio_quality",
)


def versions(project, scene):
    folder = Path(project) / "scenes" / scene
    return sorted(
        p.name for p in folder.glob("*.mp4") if p.is_file() and VALID.fullmatch(p.name)
    )


def selected(project, scene):
    path = Path(project) / "output" / "movie_scene_overrides.json"
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    if not isinstance(data, dict):
        raise ValueError("Invalid overrides")
    name = data.get(scene, "video.mp4")
    if not isinstance(name, str) or not VALID.fullmatch(name):
        raise ValueError("Unsafe video filename")
    return name


def save_selection(project, scene, filename):
    if filename not in versions(project, scene):
        raise ValueError("Video version not found")
    path = Path(project) / "output" / "movie_scene_overrides.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if not isinstance(data, dict):
        raise ValueError("Invalid overrides")
    if filename == "video.mp4":
        data.pop(scene, None)
    else:
        data[scene] = filename
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def version_qc(project, scene, filename):
    file = Path(project) / "scenes" / scene / "qc_checklist.json"
    data = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    if filename == "video.mp4":
        return {
            "overall_qc": data.get("overall_qc", "NOT_REVIEWED"),
            "checks": data.get("checks", {}),
            "approved_for_merge": False,
        }
    return (data.get("video_versions") or {}).get(filename, {})


def save_version_qc(project, scene, filename, checks, overall, approved):
    if filename not in versions(project, scene):
        raise ValueError("Missing version")
    if overall == "PASS" and any(
        checks.get(k) not in ("PASS", "PASS_USER_REVIEWED") for k in CHECKS
    ):
        raise ValueError("All checks must pass before overall PASS")
    if approved and overall != "PASS":
        raise ValueError("Cannot approve non-PASS version")
    file = Path(project) / "scenes" / scene / "qc_checklist.json"
    data = (
        json.loads(file.read_text(encoding="utf-8"))
        if file.exists()
        else {"project": Path(project).name, "scene": scene}
    )
    if filename == "video.mp4":
        data["checks"] = {k: {"status": checks[k]} for k in CHECKS}
        data["overall_qc"] = overall
    else:
        data.setdefault("video_versions", {})[filename] = {
            "overall_qc": overall,
            "checks": {k: {"status": checks[k]} for k in CHECKS},
            "approved_for_merge": approved,
            "updated_at": datetime.now(UTC).isoformat(),
        }
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, file)
