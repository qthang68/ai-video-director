"""Interactive real-video renderer for Gemini Omni Interactions API (v1beta).

Requires: pip install -U google-genai python-dotenv; ffprobe on PATH.
Run from the repository root: py render_videos_v4.py
"""
# Chức năng đã tích hợp
# Kiểm tra video.mp4 bằng FFprobe.
# Bảo vệ video thật đã hợp lệ.
# Hỏi trước khi backup file mock.
# Tự backup mock và tiếp tục render.
# Không đánh dấu FAILED khi người dùng hủy.
# Gọi Gemini Omni qua Interactions API v1beta.
# Lưu actual_duration_seconds.
# Lưu duration_difference_seconds.
# Cảnh báo khi lệch thời lượng quá 1 giây.
# Cập nhật video_jobs.json và render_manifest.json.

import base64
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

MODEL = "gemini-omni-1.2-flash"
MAX_RETRIES = 3
MAX_BATCH = 3
DURATION = "10s"
RESOLUTION = "720p"
ASPECT_RATIO = "16:9"
ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects"


def stamp():
    return datetime.now(UTC).isoformat(timespec="seconds")


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    try:
        temp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def choose_project():
    PROJECTS.mkdir(parents=True, exist_ok=True)
    projects = sorted(
        (p for p in PROJECTS.iterdir() if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not projects:
        print("No projects found in", PROJECTS)
        return None
    print("\nAVAILABLE PROJECTS")
    for i, project in enumerate(projects, 1):
        print(f"{i}. {project.name}")
    while True:
        value = input("Select project (Enter=newest, Q=quit): ").strip()
        if value.lower() == "q":
            return None
        if not value:
            return projects[0]
        if value.isdigit() and 1 <= int(value) <= len(projects):
            return projects[int(value) - 1]
        match = next((p for p in projects if p.name == value), None)
        if match:
            return match
        print("Invalid project selection.")


def load_jobs(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(isinstance(j, dict) for j in data):
        raise ValueError("video_jobs.json must contain a list of job objects")
    ids = [j.get("job_id") for j in data]
    if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("Missing or duplicate job_id")
    return data


def resolve_job_path(raw, project):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Missing path in job")
    path = Path(raw)
    if path.is_absolute():
        return path.resolve()
    candidates = [ROOT / path, project / path]
    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()
    return candidates[0].resolve()


def validate_target(raw, project):
    path = resolve_job_path(raw, project)
    scenes = (project / "scenes").resolve()
    if scenes not in path.parents or path.name.lower() != "video.mp4":
        raise ValueError(f"Output must be scenes/<scene>/video.mp4: {path}")
    return path


def ffprobe(path):
    if not path.is_file() or path.stat().st_size < 1024:
        raise ValueError("Missing or too-small video file")
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type,codec_name,width,height",
        "-of",
        "json",
        str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise ValueError("FFprobe rejected video: " + result.stderr.strip()[:300])
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        raise ValueError("No video stream")
    duration = float(data.get("format", {}).get("duration", 0))
    if duration <= 0:
        raise ValueError("Invalid video duration")
    return {
        "duration_seconds": round(duration, 3),
        "video_codec": video.get("codec_name"),
        "width": video.get("width"),
        "height": video.get("height"),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
    }


def get_client():
    from dotenv import load_dotenv
    from google import genai
    from google.genai import types

    load_dotenv(ROOT / ".env")
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY not found in environment/.env")
    return genai.Client(
        api_key=key, http_options=types.HttpOptions(api_version="v1beta")
    )


def extract_video(interaction):
    video = getattr(interaction, "output_video", None)
    if video is None:
        raise RuntimeError(
            "No inline output_video in response; inspect interaction ID for asynchronous/URI delivery"
        )
    data = getattr(video, "data", None)
    if not data:
        raise RuntimeError(
            "No inline video data returned; URI delivery is not supported by this version"
        )
    if isinstance(data, bytes):
        try:
            return base64.b64decode(data, validate=True)
        except (ValueError, base64.binascii.Error):
            return data
    if isinstance(data, str):
        return base64.b64decode(data, validate=True)
    raise RuntimeError("Unexpected output_video.data type")


def refresh_manifest(project, jobs):
    scenes = {}
    counts = {s: 0 for s in ("completed", "pending", "rendering", "failed")}
    for job in jobs:
        status = job.get("status", "pending")
        if status not in counts:
            status = "failed"
        counts[status] += 1
        raw = job.get("output_video")
        exists = False
        if raw:
            try:
                ffprobe(resolve_job_path(raw, project))
                exists = True
            except (ValueError, OSError, subprocess.TimeoutExpired):
                pass
        scenes[job["job_id"]] = {
            "scene_number": job.get("scene_number"),
            "status": status,
            "retry_count": job.get("retry_count", 0),
            "render_attempts": job.get("render_attempts", 0),
            "last_error": job.get("last_error"),
            "started_at": job.get("started_at"),
            "completed_at": job.get("completed_at"),
            "duration_seconds": job.get("duration_seconds"),
            "actual_duration_seconds": job.get("actual_duration_seconds"),
            "duration_difference_seconds": job.get("duration_difference_seconds"),
            "render_duration_seconds": job.get("render_duration_seconds"),
            "render_engine": job.get("render_engine", "unknown"),
            "prompt_file": job.get("omni_prompt_file") or job.get("prompt_file"),
            "output_video": raw,
            "video_exists": exists,
            "health": (
                "OK"
                if status == "completed" and exists
                else ("MISSING_VIDEO" if status == "completed" else status.upper())
            ),
        }
    n = len(jobs)
    ready = n > 0 and counts["completed"] == n
    manifest = {
        "manifest_version": "1.2",
        "render_engine": "gemini_omni",
        "project": project.name,
        "generated_at": stamp(),
        "scene_count": n,
        **counts,
        "completion_rate": round(100 * counts["completed"] / n, 1) if n else 0,
        "failed_scenes": [i for i, s in scenes.items() if s["status"] == "failed"],
        "ready_for_render": ready,
        "ready_for_merge": ready and all(s["video_exists"] for s in scenes.values()),
        "scenes": scenes,
    }
    atomic_json(project / "output" / "render_manifest.json", manifest)


def handle_existing_video(target):

    if not target.exists():
        return True

    print("\n=================================")
    print("EXISTING VIDEO DETECTED")
    print("=================================")

    print(f"File: {target}")

    # Check whether existing video is valid

    try:
        media_info = ffprobe(target)

    except Exception as e:
        print("\nExisting video is invalid or mock.")
        print(f"Reason: {e}")

    else:
        print("\nExisting video is valid.")

        print(f"Duration: {media_info['duration_seconds']}s")

        print(f"Codec: {media_info['video_codec']}")

        print("\nValid videos are protected.")
        print("Rendering cancelled.")

        return False

    # --------------------------------------
    # BACKUP OPTIONS
    # --------------------------------------

    print("\nOptions:")
    print("1. Backup mock and continue")
    print("2. Skip this scene")
    print("3. Cancel")

    choice = input("\nSelect option: ").strip()

    if choice != "1":
        print("\nOperation cancelled.")
        return False

    # --------------------------------------
    # CREATE BACKUP
    # --------------------------------------

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

    backup_file = target.with_name(f"video_mock_backup_{timestamp}.bak")

    try:
        target.rename(backup_file)

    except OSError as e:
        print(f"\nBackup failed: {e}")
        return False

    print("\nBackup created:")
    print(backup_file)

    print("\nReady for real rendering.")

    return True


def process_job(client, project, jobs, job, jobs_path):

    job_id = job["job_id"]

    job.setdefault("retry_count", 0)
    job.setdefault("render_attempts", 0)

    # ======================================
    # RETRY LIMIT
    # ======================================

    if job["retry_count"] >= MAX_RETRIES:
        print(f"{job_id}: Maximum retries exceeded.")

        return False

    # ======================================
    # PREPARE PATHS
    # ======================================

    try:
        scene_json = resolve_job_path(job["scene_json"], project)

        prompt_path = scene_json.parent / "omni_prompt.txt"

        if not prompt_path.is_file():
            raise FileNotFoundError(
                f"Missing {prompt_path}. Run prepare_omni_prompts.py."
            )

        prompt = prompt_path.read_text(encoding="utf-8").strip()

        if not prompt:
            raise ValueError("Empty omni_prompt.txt")

        target = validate_target(job.get("output_video"), project)

    except (OSError, ValueError, KeyError) as e:
        print(f"\nPreflight validation failed: {e}")

        return False

    # ======================================
    # AUTO BACKUP MOCK VIDEO
    # ======================================

    if not handle_existing_video(target):
        print(f"\nSkipped: {job_id}")

        return False

    # ======================================
    # INITIALIZE RENDER
    # ======================================

    start = time.perf_counter()

    job.update(
        status="rendering",
        started_at=stamp(),
        completed_at=None,
        last_error=None,
        render_duration_seconds=None,
        actual_duration_seconds=None,
        duration_difference_seconds=None,
        render_engine="gemini_omni",
    )

    job["render_attempts"] += 1

    atomic_json(jobs_path, jobs)

    refresh_manifest(project, jobs)

    tmp = None

    # ======================================
    # REAL VIDEO RENDER
    # ======================================

    try:
        print(f"\nSubmitting {job_id} ({MODEL})...")

        # ----------------------------------
        # GEMINI OMNI INTERACTIONS API
        # ----------------------------------

        interaction = client.interactions.create(
            model=MODEL,
            input=prompt,
            response_format={
                "type": "video",
                "duration": DURATION,
                "aspect_ratio": ASPECT_RATIO,
                "resolution": RESOLUTION,
            },
        )

        # ----------------------------------
        # SAVE INTERACTION ID
        # ----------------------------------

        job["interaction_id"] = getattr(interaction, "id", None)

        atomic_json(jobs_path, jobs)

        # ----------------------------------
        # EXTRACT VIDEO
        # ----------------------------------

        content = extract_video(interaction)

        target.parent.mkdir(parents=True, exist_ok=True)

        tmp = target.with_name(target.stem + ".partial.mp4")

        if tmp.exists():
            raise FileExistsError(f"Temporary video already exists: {tmp}")

        tmp.write_bytes(content)

        # ==================================
        # FFPROBE VALIDATION
        # ==================================

        info = ffprobe(tmp)

        # ==================================
        # ACTUAL DURATION
        # ==================================

        actual_duration = info["duration_seconds"]

        planned_duration = job.get("duration_seconds")

        job["actual_duration_seconds"] = actual_duration

        duration_difference = None

        if isinstance(planned_duration, (int, float)) and not isinstance(
            planned_duration, bool
        ):
            duration_difference = round(actual_duration - planned_duration, 3)

        job["duration_difference_seconds"] = duration_difference

        # ==================================
        # DURATION WARNING
        # ==================================

        if duration_difference is not None and abs(duration_difference) > 1.0:
            print(f"\nWARNING: {job_id}")

            print(f"Planned duration: {planned_duration}s")

            print(f"Actual duration: {actual_duration}s")

            print(f"Difference: {duration_difference:+.3f}s")

        # ==================================
        # SAVE REAL VIDEO
        # ==================================

        tmp.replace(target)

        # ==================================
        # MARK COMPLETED
        # ==================================

        job.update(
            status="completed",
            completed_at=stamp(),
            last_error=None,
            render_duration_seconds=round(time.perf_counter() - start, 2),
            media_info=info,
        )

        print("\n=================================")
        print("VIDEO RENDER COMPLETED")
        print("=================================")

        print(f"Job: {job_id}")

        print(f"Video: {target}")

        print(f"Actual duration: {actual_duration:.3f}s")

        if duration_difference is not None:
            print(f"Duration difference: {duration_difference:+.3f}s")

        print(f"Render duration: {job['render_duration_seconds']}s")

        return True

    # ======================================
    # HANDLE RENDER FAILURE
    # ======================================

    except Exception as exc:
        job["retry_count"] += 1

        job.update(
            status="failed",
            last_error=(f"{type(exc).__name__}: {exc}")[:800],
            render_duration_seconds=round(time.perf_counter() - start, 2),
            completed_at=None,
            actual_duration_seconds=None,
            duration_difference_seconds=None,
        )

        print("\n=================================")
        print("VIDEO RENDER FAILED")
        print("=================================")

        print(f"Job: {job_id}")

        print(f"Error: {job['last_error']}")

        print(f"Retry count: {job['retry_count']}")

        return False

    # ======================================
    # SAVE FINAL STATUS
    # ======================================

    finally:
        # ----------------------------------
        # CLEAN TEMPORARY VIDEO
        # ----------------------------------

        if tmp is not None:
            tmp.unlink(missing_ok=True)

        # ----------------------------------
        # SAVE JOBS
        # ----------------------------------

        atomic_json(jobs_path, jobs)

        # ----------------------------------
        # REFRESH MANIFEST
        # ----------------------------------

        refresh_manifest(project, jobs)


def show_stats(jobs):
    print("\nJOB STATUS")
    for status in ("completed", "pending", "rendering", "failed"):
        print(f"{status:10}: {sum(j.get('status') == status for j in jobs)}")
    print("Total     :", len(jobs))


def show_failed(jobs):
    failed = [j for j in jobs if j.get("status") == "failed"]
    if not failed:
        print("No failed jobs.")
    for j in failed:
        print(
            f"{j['job_id']}: attempts={j.get('render_attempts', 0)}, "
            f"retries={j.get('retry_count', 0)}, error={j.get('last_error')}"
        )


def verify_completed_videos(project, jobs, jobs_path):

    invalid_jobs = []

    print("\n=================================")
    print("VERIFY COMPLETED VIDEOS")
    print("=================================")

    for job in jobs:
        if job.get("status") != "completed":
            continue

        job_id = job.get("job_id", "unknown")

        try:
            video_path = resolve_job_path(job["output_video"], project)

            info = ffprobe(video_path)

            print(f"OK: {job_id}")
            print(f"    Duration: {info['duration_seconds']}s")

        except Exception as e:
            print(f"INVALID: {job_id}")
            print(f"    Reason: {e}")

            invalid_jobs.append(job)

    print(f"\nInvalid videos: {len(invalid_jobs)}")

    if not invalid_jobs:
        return

    answer = input("\nReset invalid jobs to pending? (y/N): ").strip().lower()

    if answer != "y":
        return

    for job in invalid_jobs:
        job["status"] = "pending"
        job["retry_count"] = 0
        job["last_error"] = None
        job["started_at"] = None
        job["completed_at"] = None
        job["render_duration_seconds"] = None

    atomic_json(jobs_path, jobs)

    refresh_manifest(project, jobs)

    print(f"\nReset {len(invalid_jobs)} jobs to pending.")


# ==========================================
# IMPORT EXISTING VIDEO
# ==========================================


def import_existing_video(project, jobs, jobs_path):

    print("\n=================================")
    print("IMPORT EXISTING VIDEO")
    print("=================================")

    if not jobs:
        print("No jobs found.")
        return

    for index, job in enumerate(jobs, start=1):
        print(f"{index}. {job['job_id']} ({job.get('status', 'unknown')})")

    selection = input("\nSelect job number (Q=cancel): ").strip()

    if selection.lower() == "q":
        return

    if not selection.isdigit():
        print("Invalid selection.")
        return

    index = int(selection)

    if not 1 <= index <= len(jobs):
        print("Invalid job number.")
        return

    job = jobs[index - 1]

    job_id = job["job_id"]

    # --------------------------------------
    # RESOLVE PATHS
    # --------------------------------------

    try:
        target_video = validate_target(job.get("output_video"), project)

    except (ValueError, OSError) as e:
        print(f"Invalid output path: {e}")
        return

    scene_dir = target_video.parent

    default_source = scene_dir / "video_real_test.mp4"

    print(f"\nJob: {job_id}")

    print(f"Default source: {default_source}")

    source_input = input("\nSource MP4 (Enter=default): ").strip().strip('"')

    if source_input:
        source_video = Path(source_input)

        if not source_video.is_absolute():
            source_video = (ROOT / source_video).resolve()

    else:
        source_video = default_source

    # --------------------------------------
    # SOURCE VALIDATION
    # --------------------------------------

    if not source_video.is_file():
        print(f"\nSource video not found: {source_video}")
        return

    try:
        media_info = ffprobe(source_video)

    except Exception as e:
        print(f"\nInvalid source video: {e}")
        return

    print("\nVIDEO VALIDATION")

    print(f"Duration : {media_info['duration_seconds']}s")

    print(f"Codec    : {media_info['video_codec']}")

    print(f"Size     : {media_info['width']}x{media_info['height']}")

    print(f"Audio    : {media_info['has_audio']}")

    # --------------------------------------
    # CHECK EXISTING TARGET
    # --------------------------------------

    if target_video.exists():
        print("\nTarget video already exists.")

        try:
            ffprobe(target_video)

            print("Existing target is a valid video.")

        except Exception:
            print("Existing target is invalid or mock.")

        answer = input("\nBackup existing target and replace? (y/N): ").strip().lower()

        if answer != "y":
            print("Import cancelled.")
            return

    # --------------------------------------
    # CONFIRM IMPORT
    # --------------------------------------

    print(f"\nSource : {source_video}")
    print(f"Target : {target_video}")

    confirm = input("\nImport this video? (y/N): ").strip().lower()

    if confirm != "y":
        print("Import cancelled.")
        return

    # --------------------------------------
    # IMPORT
    # --------------------------------------

    target_video.parent.mkdir(parents=True, exist_ok=True)

    backup_file = None
    temporary_file = target_video.with_name("video.importing.mp4")

    try:
        if target_video.exists():
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

            backup_file = target_video.with_name(f"video_backup_{timestamp}.bak")

            target_video.rename(backup_file)

            print(f"\nBackup created: {backup_file}")

        shutil.copy2(source_video, temporary_file)

        imported_info = ffprobe(temporary_file)

        # --------------------------------------
        # DURATION VALIDATION
        # --------------------------------------

        planned_duration = job.get("duration_seconds")

        actual_duration = imported_info.get("duration_seconds")

        job["actual_duration_seconds"] = actual_duration

        if (
            isinstance(planned_duration, (int, float))
            and not isinstance(planned_duration, bool)
            and isinstance(actual_duration, (int, float))
            and not isinstance(actual_duration, bool)
        ):
            job["duration_difference_seconds"] = round(
                actual_duration - planned_duration, 3
            )

        else:
            job["duration_difference_seconds"] = None

        temporary_file.replace(target_video)

        # ----------------------------------
        # UPDATE JOB
        # ----------------------------------

        job["status"] = "completed"

        job["render_engine"] = "gemini_omni"

        job["last_error"] = None

        job["completed_at"] = stamp()

        job["retry_count"] = 0

        job["render_duration_seconds"] = None

        job["media_info"] = imported_info

        job["imported_from"] = str(source_video)

        job["imported_at"] = stamp()

        # ----------------------------------
        # SAVE JOBS
        # ----------------------------------

        atomic_json(jobs_path, jobs)

        # ----------------------------------
        # REFRESH MANIFEST
        # ----------------------------------

        refresh_manifest(project, jobs)

        print("\n=================================")
        print("VIDEO IMPORT COMPLETED")
        print("=================================")

        print(f"Job    : {job_id}")
        print("Status : completed")
        print(f"Video  : {target_video}")

        print("\nJob and manifest updated.")

    except Exception as e:
        print(f"\nImport failed: {e}")

        if (
            backup_file is not None
            and backup_file.exists()
            and not target_video.exists()
        ):
            backup_file.rename(target_video)

            print("Previous video restored.")

    finally:
        temporary_file.unlink(missing_ok=True)


def main():
    if not shutil.which("ffprobe"):
        print("ffprobe not found on PATH.")
        return 1
    project = choose_project()
    if project is None:
        return 0
    jobs_path = project / "jobs" / "video_jobs.json"
    if not jobs_path.is_file():
        print("Missing", jobs_path)
        return 1
    try:
        jobs = load_jobs(jobs_path)
    except (OSError, ValueError) as exc:
        print("Cannot load jobs:", exc)
        return 1
    refresh_manifest(project, jobs)
    while True:
        print("\nRENDER MANAGER v4 (REAL API)")
        print("1. Render one pending/failed scene")
        print("2. Render pending jobs (limited batch)")
        print("3. Retry failed jobs (limited batch)")
        print("4. Show statistics")
        print("5. Show failed jobs")
        print("6. Reset retry counters for failed jobs")
        print("7. Verify completed videos")
        print("8. Import existing video")
        print("Q. Quit")
        choice = input("Select option: ").strip().upper()
        if choice == "Q":
            return 0
        if choice == "4":
            show_stats(jobs)
            continue
        if choice == "5":
            show_failed(jobs)
            continue
        if choice == "6":
            failed = [j for j in jobs if j.get("status") == "failed"]
            if (
                failed
                and input(
                    f"Reset retry counters for {len(failed)} failed jobs? (y/N): "
                )
                .strip()
                .lower()
                == "y"
            ):
                for j in failed:
                    j["retry_count"] = 0
                atomic_json(jobs_path, jobs)
                refresh_manifest(project, jobs)
            continue

        if choice == "7":
            verify_completed_videos(project, jobs, jobs_path)

            continue

        if choice == "8":
            import_existing_video(project, jobs, jobs_path)

            continue

        if choice not in ("1", "2", "3"):
            print("Invalid option")
            continue
        if choice == "1":
            eligible = [j for j in jobs if j.get("status") in ("pending", "failed")]
            for i, j in enumerate(eligible, 1):
                print(f"{i}. {j['job_id']} ({j.get('status')})")
            if not eligible:
                print("No eligible jobs")
                continue
            selection = input("Select job number: ").strip()
            if not selection.isdigit() or not 1 <= int(selection) <= len(eligible):
                print("Invalid selection")
                continue
            selected = [eligible[int(selection) - 1]]
        else:
            wanted = "pending" if choice == "2" else "failed"
            selected = [j for j in jobs if j.get("status") == wanted][:MAX_BATCH]
        if not selected:
            print("No eligible jobs")
            continue
        print("Selected:", ", ".join(j["job_id"] for j in selected))
        print(
            f"Real API: {MODEL}, {DURATION}, {RESOLUTION}; requests may incur charges."
        )
        if (
            input("Submit these video generation requests? (type YES): ").strip()
            != "YES"
        ):
            print("Cancelled")
            continue
        try:
            client = get_client()
        except (ImportError, RuntimeError) as exc:
            print("Client setup failed:", exc)
            continue
        for j in selected:
            process_job(client, project, jobs, j, jobs_path)
        client.close()
        show_stats(jobs)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nInterrupted. Review rendering jobs before retrying.")
        sys.exit(130)
