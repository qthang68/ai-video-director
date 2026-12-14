"""Non-interactive, project-scoped Gemini Omni rendering service.

Uses the proven Gemini Interactions v1beta request, without CLI input().
No request is sent unless explicitly authorized by the caller.
"""

# 1. Chức năng đã tích hợp
# Chọn project bằng tên chính xác.
# Render một scene bằng Gemini Omni 1.2 Flash.
# Sử dụng Interactions API v1beta.
# Không yêu cầu nhập dữ liệu từ terminal.
# Kiểm tra MP4 bằng FFprobe.
# Bảo vệ video hợp lệ.
# Sao lưu mock khi được cho phép.
# Cập nhật video_jobs.json.
# Đồng bộ render_manifest.json qua helper của renderer v4.
# Giới hạn retry.
# Yêu cầu xác nhận trước khi gửi request có tính phí.

import base64
import json
import math
import os
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects"
MODEL = "gemini-omni-1.2-flash"


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def save_json(path, data):
    temp = path.with_name(path.name + ".tmp")
    try:
        temp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def probe(path):
    if not shutil.which("ffprobe"):
        raise RuntimeError("ffprobe is not on PATH")
    if not path.is_file() or path.stat().st_size < 1024:
        raise ValueError("Not a valid MP4")
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=45,
    )
    if result.returncode:
        raise ValueError("ffprobe rejected MP4: " + result.stderr[-300:])
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    duration = float(data.get("format", {}).get("duration") or 0)
    if not video or not math.isfinite(duration) or duration <= 0:
        raise ValueError("MP4 has no valid video stream/duration")
    return {
        "duration_seconds": round(duration, 3),
        "video_codec": video.get("codec_name"),
        "width": video.get("width"),
        "height": video.get("height"),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
    }


def get_project(name):
    if not isinstance(name, str) or not name or Path(name).name != name:
        raise ValueError("Use a project directory name, not a path")
    project = (PROJECTS / name).resolve()
    if project.parent != PROJECTS.resolve() or not project.is_dir():
        raise ValueError("Project not found")
    return project


def resolve_job_path(raw, project):
    path = Path(raw)
    if path.is_absolute():
        return path.resolve()
    candidates = [ROOT / path, project / path]
    return next(
        (p.resolve() for p in candidates if p.exists()), candidates[0].resolve()
    )


def inspect_scene(project_name, job_id):
    project = get_project(project_name)
    path = project / "jobs" / "video_jobs.json"
    jobs = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(jobs, list):
        raise ValueError("Invalid video_jobs.json")
    job = next(
        (j for j in jobs if isinstance(j, dict) and j.get("job_id") == job_id), None
    )
    if job is None:
        raise ValueError("Job not found")
    target = resolve_job_path(job["output_video"], project)
    if (
        target.name != "video.mp4"
        or (project / "scenes").resolve() not in target.parents
    ):
        raise ValueError("Unsafe output path")
    prompt = target.parent / "omni_prompt.txt"
    if not prompt.is_file() or not prompt.read_text(encoding="utf-8").strip():
        raise ValueError("Missing or empty omni_prompt.txt")
    existing = "NONE"
    if target.exists():
        try:
            probe(target)
            existing = "VALID"
        except ValueError:
            existing = "INVALID"
    return {
        "project": project.name,
        "job_id": job_id,
        "status": job.get("status"),
        "existing_video": existing,
        "target": str(target),
        "prompt": str(prompt),
        "model": MODEL,
        "duration": "10s",
        "resolution": "720p",
    }


def render_one_scene(
    project_name,
    job_id,
    *,
    authorize_paid_request=False,
    backup_invalid=False,
    max_retries=3,
):
    """Render exactly one pending/failed scene; raises on failure.

    Must be invoked only after explicit user consent in the UI.
    """
    if authorize_paid_request is not True:
        raise PermissionError("Explicit paid-request authorization required")
    project = get_project(project_name)
    jobs_path = project / "jobs" / "video_jobs.json"
    jobs = json.loads(jobs_path.read_text(encoding="utf-8"))
    job = next(
        (j for j in jobs if isinstance(j, dict) and j.get("job_id") == job_id), None
    )
    if job is None or job.get("status") not in ("pending", "failed"):
        raise ValueError("Job must be pending or failed")
    if int(job.get("retry_count") or 0) >= max_retries:
        raise ValueError("Retry limit reached")
    detail = inspect_scene(project_name, job_id)
    target = Path(detail["target"])
    if detail["existing_video"] == "VALID":
        raise FileExistsError("Valid video already exists")
    if detail["existing_video"] == "INVALID" and not backup_invalid:
        raise FileExistsError("Invalid video exists; explicit backup consent required")
    backup = None
    if detail["existing_video"] == "INVALID":
        backup = target.with_name(
            "video_mock_backup_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".bak"
        )
        target.rename(backup)
    start = time.monotonic()
    job.update(
        status="rendering",
        started_at=now(),
        completed_at=None,
        last_error=None,
        render_attempts=int(job.get("render_attempts") or 0) + 1,
    )
    save_json(jobs_path, jobs)
    temp = target.with_name("video.partial.mp4")
    client = None
    try:
        if temp.exists():
            raise FileExistsError("Partial video already exists")
        from dotenv import load_dotenv
        from google import genai
        from google.genai import types

        load_dotenv(ROOT / ".env")
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("GEMINI_API_KEY missing")
        client = genai.Client(
            api_key=key, http_options=types.HttpOptions(api_version="v1beta")
        )
        response = client.interactions.create(
            model=MODEL,
            input=Path(detail["prompt"]).read_text(encoding="utf-8"),
            response_format={
                "type": "video",
                "duration": "10s",
                "aspect_ratio": "16:9",
                "resolution": "720p",
            },
        )
        job["interaction_id"] = getattr(response, "id", None)
        save_json(jobs_path, jobs)
        video = getattr(response, "output_video", None)
        payload = getattr(video, "data", None)
        if not payload:
            raise RuntimeError("No inline video returned; inspect interaction ID")
        if isinstance(payload, str):
            content = base64.b64decode(payload, validate=True)
        elif isinstance(payload, bytes):
            try:
                content = base64.b64decode(payload, validate=True)
            except (ValueError, base64.binascii.Error):
                content = payload
        else:
            raise TypeError("Unsupported video payload")
        temp.write_bytes(content)
        info = probe(temp)
        temp.replace(target)
        planned = job.get("duration_seconds")
        difference = (
            round(info["duration_seconds"] - planned, 3)
            if isinstance(planned, (int, float)) and not isinstance(planned, bool)
            else None
        )
        job.update(
            status="completed",
            completed_at=now(),
            render_engine="gemini_omni",
            render_duration_seconds=round(time.monotonic() - start, 2),
            actual_duration_seconds=info["duration_seconds"],
            duration_difference_seconds=difference,
            media_info=info,
            last_error=None,
        )
        return {
            "success": True,
            "job_id": job_id,
            "video": str(target),
            "media_info": info,
            "backup": str(backup) if backup else None,
        }
    except Exception as exc:
        job.update(
            status="failed",
            last_error=f"{type(exc).__name__}: {exc}"[:800],
            retry_count=int(job.get("retry_count") or 0) + 1,
            render_duration_seconds=round(time.monotonic() - start, 2),
        )
        raise
    finally:
        temp.unlink(missing_ok=True)
        save_json(jobs_path, jobs)
        if client is not None:
            client.close()
        # Rebuild manifest using the existing renderer's shared helper.
        try:
            from render_videos_v4 import refresh_manifest

            refresh_manifest(project, jobs)
        except ImportError:
            pass
