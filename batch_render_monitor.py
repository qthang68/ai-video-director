"""Read-only Batch Render Monitor v2.6.3. Never submits Gemini requests.

Usage: py batch_render_monitor.py future_earth_2050
"""

# 1. Chức năng đã triển khai
# Chức năng	Trạng thái
# Đọc Persistent Batch State	✅
# Đọc Persistent Batch Lock	✅
# Đọc video_jobs.json	✅
# Kiểm tra MP4 bằng FFprobe	✅
# Hiển thị Interaction ID	✅
# Phát hiện State Mismatch	✅
# Cảnh báo REVIEW_REQUIRED	✅
# Không gọi Gemini API	✅
# Quan trọng: Monitor chỉ đọc dữ liệu, không tự động thay đổi trạng thái hoặc xóa khóa.

import argparse
import json

from persistent_batch_lock import read_lock
from persistent_batch_state import read as read_state
from render_service import get_project, probe


def monitor_batch(project_name, *, validate_mp4=True):
    project = get_project(project_name)
    state = read_state(project)
    lock = read_lock(project)
    jobs_file = project / "jobs" / "video_jobs.json"
    jobs = json.loads(jobs_file.read_text(encoding="utf-8"))
    if not isinstance(jobs, list):
        raise ValueError("video_jobs.json must contain a list")
    indexed = {
        j["job_id"]: j
        for j in jobs
        if isinstance(j, dict) and isinstance(j.get("job_id"), str)
    }
    ids = (state or {}).get("job_ids") or (lock or {}).get("job_ids") or list(indexed)
    rows, warnings = [], []
    for ident in ids:
        job = indexed.get(ident)
        if job is None:
            warnings.append(f"{ident}: job missing from video_jobs.json")
            continue
        video = (project / "scenes" / ident / "video.mp4").resolve()
        if (project / "scenes").resolve() not in video.parents:
            raise ValueError("Unsafe scene path")
        media, validity = None, "MISSING"
        if video.is_file():
            validity = "UNCHECKED"
            if validate_mp4:
                try:
                    media = probe(video)
                    validity = "VALID"
                except (OSError, ValueError, RuntimeError) as exc:
                    validity = "INVALID"
                    warnings.append(f"{ident}: MP4 validation failed: {exc}")
        status = job.get("status", "unknown")
        if status == "completed" and validity != "VALID" and validate_mp4:
            warnings.append(f"{ident}: completed job lacks validated MP4")
        rows.append(
            {
                "job_id": ident,
                "job_status": status,
                "interaction_id": job.get("interaction_id"),
                "video_status": validity,
                "video_path": str(video),
                "media_info": media,
                "last_error": job.get("last_error"),
            }
        )
    phase = (state or {}).get("phase")
    if (
        phase == "RUNNING"
        and rows
        and all(
            r["job_status"] == "completed" and r["video_status"] == "VALID"
            for r in rows
        )
    ):
        warnings.append(
            "STATE MISMATCH: batch RUNNING while all selected jobs have valid completed MP4s. Review lock and process before acknowledging."
        )
    if lock and phase in ("COMPLETED", "FAILED"):
        warnings.append(
            "STATE MISMATCH: terminal batch state with persistent lock still present"
        )
    if lock and state and lock.get("batch_id") != state.get("batch_id"):
        warnings.append("STATE MISMATCH: batch IDs differ between lock and state")
    return {
        "project": project.name,
        "batch_state": state,
        "lock": lock,
        "scenes": rows,
        "warnings": warnings,
        "requires_review": bool(warnings)
        or bool(lock)
        or phase in ("RUNNING", "REVIEW_REQUIRED"),
        "read_only": True,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    args = parser.parse_args()
    print(json.dumps(monitor_batch(args.project), indent=2, ensure_ascii=False))
