import json
import math
import subprocess
from datetime import datetime
from pathlib import Path

# ==========================================
# DURATION SYNC CONFIG
# ==========================================

DURATION_TOLERANCE_SECONDS = 1.0

SUBTITLE_SYNC_TOLERANCE_SECONDS = 0.1

# ==========================================
# DURATION SYNC VALIDATION
# ==========================================


def validate_duration_sync(project_dir, jobs):

    output_dir = project_dir / "output"

    reports = sorted(
        output_dir.glob("subtitle_report_*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    if not reports:
        return {
            "status": "PENDING",
            "reason": "Subtitle report not found",
            "fix": "Run subtitles.py",
        }

    try:
        with open(reports[0], "r", encoding="utf-8") as f:
            report = json.load(f)

    except (OSError, json.JSONDecodeError) as e:
        return {"status": "NOT_SYNCED", "reason": str(e), "fix": "Run subtitles.py"}

    if report.get("project") != project_dir.name:
        return {
            "status": "NOT_SYNCED",
            "reason": "Subtitle report project mismatch",
            "fix": "Run subtitles.py",
        }

    if report.get("ready_for_final_merge") is not True:
        return {
            "status": "PENDING",
            "reason": "Subtitle timings are not fully actual",
            "fix": "Render remaining scenes and run subtitles.py",
        }

    timings = report.get("scene_timings", [])

    if not isinstance(timings, list):
        return {
            "status": "NOT_SYNCED",
            "reason": "Invalid scene_timings",
            "fix": "Run subtitles.py",
        }

    if len(timings) != len(jobs):
        return {
            "status": "NOT_SYNCED",
            "reason": "Scene count mismatch",
            "fix": "Run subtitles.py",
        }

    timing_map = {}

    for timing in timings:
        if not isinstance(timing, dict):
            return {
                "status": "NOT_SYNCED",
                "reason": "Invalid timing entry",
                "fix": "Run subtitles.py",
            }

        number = timing.get("scene_number")

        if number in timing_map:
            return {
                "status": "NOT_SYNCED",
                "reason": "Duplicate subtitle scene number",
                "fix": "Run subtitles.py",
            }

        timing_map[number] = timing

    total_actual = 0.0

    for job in jobs:
        number = job.get("scene_number")

        actual = job.get("actual_duration_seconds")

        if actual is None:
            media_info = job.get("media_info", {})

            if isinstance(media_info, dict):
                actual = media_info.get("duration_seconds")

        if (
            not isinstance(actual, (int, float))
            or isinstance(actual, bool)
            or not math.isfinite(actual)
            or actual <= 0
        ):
            return {
                "status": "PENDING",
                "reason": f"Scene {number}: actual duration unavailable",
                "fix": "Verify video and update job duration",
            }

        timing = timing_map.get(number)

        if timing is None:
            return {
                "status": "NOT_SYNCED",
                "reason": f"Scene {number}: subtitle timing missing",
                "fix": "Run subtitles.py",
            }

        subtitle_duration = timing.get("duration_seconds")

        if (
            not isinstance(subtitle_duration, (int, float))
            or isinstance(subtitle_duration, bool)
            or not math.isfinite(subtitle_duration)
        ):
            return {
                "status": "NOT_SYNCED",
                "reason": f"Scene {number}: invalid subtitle duration",
                "fix": "Run subtitles.py",
            }

        difference = abs(actual - subtitle_duration)

        if difference > SUBTITLE_SYNC_TOLERANCE_SECONDS:
            return {
                "status": "NOT_SYNCED",
                "reason": (f"Scene {number}: duration mismatch {difference:.3f}s"),
                "fix": "Run subtitles.py",
            }

        total_actual += actual

    subtitle_total = report.get("duration_seconds")

    if (
        not isinstance(subtitle_total, (int, float))
        or isinstance(subtitle_total, bool)
        or not math.isfinite(subtitle_total)
        or abs(total_actual - subtitle_total) > SUBTITLE_SYNC_TOLERANCE_SECONDS
    ):
        return {
            "status": "NOT_SYNCED",
            "reason": "Total subtitle duration mismatch",
            "fix": "Run subtitles.py",
        }

    return {
        "status": "SYNCED",
        "reason": "All scene durations match subtitles",
        "fix": None,
        "total_duration_seconds": round(total_actual, 3),
    }


# ==========================================
# PROJECT SELECTION
# ==========================================

projects_dir = Path("projects")

projects_dir.mkdir(parents=True, exist_ok=True)

projects = sorted(
    [p for p in projects_dir.iterdir() if p.is_dir()],
    key=lambda p: p.stat().st_mtime,
    reverse=True,
)

if not projects:
    raise Exception("No projects found.")

print("\n=================================")
print("AVAILABLE PROJECTS")
print("=================================\n")

for idx, project in enumerate(projects, start=1):
    print(f"{idx}. {project.name}")

selection = input("\nSelect project (Enter=newest): ").strip()

if selection == "":
    project_dir = projects[0]

elif selection.isdigit():
    project_dir = projects[int(selection) - 1]

else:
    matches = [p for p in projects if p.name == selection]

    if not matches:
        raise Exception("Project not found.")

    project_dir = matches[0]

# ==========================================
# REPORT
# ==========================================

errors = []
warnings = []


# ==========================================
# HELPERS
# ==========================================


def add_error(message, fix=None):

    if fix:
        errors.append(f"{message}\n   FIX: {fix}")

    else:
        errors.append(message)


def add_warning(message, fix=None):

    if fix:
        warnings.append(f"{message}\n   FIX: {fix}")

    else:
        warnings.append(message)


# ==========================================
# ROOT FILES
# ==========================================

for file_name in ["project.json", "video_plan.json"]:
    file_path = project_dir / file_name

    if not file_path.exists():
        add_error(f"Missing {file_name}", "Run video_agent.py")

# ==========================================
# SCENES
# ==========================================

scenes_dir = project_dir / "scenes"

scene_count = 0

jobs_count = 0

completed_jobs = 0
pending_jobs = 0
rendering_jobs = 0
failed_jobs = 0

if scenes_dir.exists():
    scene_folders = sorted([p for p in scenes_dir.iterdir() if p.is_dir()])

    scene_count = len(scene_folders)

    for scene in scene_folders:
        for file_name in [
            "scene.json",
            "prompt.txt",
            "omni_prompt.txt",
            "narration.txt",
        ]:
            file_path = scene / file_name

            if not file_path.exists():
                if file_name == "omni_prompt.txt":
                    add_error(
                        f"{scene.name}: Missing omni_prompt.txt",
                        "Run prepare_omni_prompts.py",
                    )

                elif file_name == "prompt.txt":
                    add_error(
                        f"{scene.name}: Missing prompt.txt", "Run split_scenes.py"
                    )

                elif file_name == "narration.txt":
                    add_error(
                        f"{scene.name}: Missing narration.txt", "Run split_scenes.py"
                    )

                elif file_name == "scene.json":
                    add_error(
                        f"{scene.name}: Missing scene.json", "Run split_scenes.py"
                    )

                else:
                    add_error(f"{scene.name}: Missing {file_name}")

else:
    add_error("Scenes folder not found", "Run split_scenes.py")

# ==========================================
# JOBS
# ==========================================

jobs_file = project_dir / "jobs" / "video_jobs.json"

if jobs_file.exists():
    try:
        with open(jobs_file, "r", encoding="utf-8") as f:
            jobs = json.load(f)

        jobs_count = len(jobs)

        seen_numbers = set()

        valid_statuses = ["pending", "rendering", "completed", "failed"]

        duration_mismatch_count = 0

        for job in jobs:
            job_id = job.get("job_id", "unknown")

            # ------------------------------
            # STATUS
            # ------------------------------

            status = job.get("status")

            if status == "completed":
                completed_jobs += 1

            elif status == "pending":
                pending_jobs += 1

            elif status == "rendering":
                rendering_jobs += 1

            elif status == "failed":
                failed_jobs += 1

            if status not in valid_statuses:
                add_error(
                    f"Invalid status -> {job_id}: {status}", "Run render_videos_v3.py"
                )

            # ------------------------------
            # SCENE NUMBER
            # ------------------------------

            scene_number = job.get("scene_number")

            if scene_number is None:
                add_error(
                    f"Missing scene_number -> {job_id}", "Run generate_video_jobs.py"
                )

            else:
                if scene_number in seen_numbers:
                    add_error(
                        f"Duplicate scene_number: {scene_number}",
                        "Run generate_video_jobs.py",
                    )

                seen_numbers.add(scene_number)

            # ------------------------------
            # SCENE JSON
            # ------------------------------

            scene_json = job.get("scene_json")

            if scene_json and not Path(scene_json).exists():
                add_error(f"Missing scene_json -> {job_id}", "Run split_scenes.py")

            # ------------------------------
            # PROMPT FILE
            # ------------------------------

            prompt_file = job.get("prompt_file")

            if prompt_file and not Path(prompt_file).exists():
                add_error(
                    f"Missing prompt_file -> {job_id}",
                    "Run split_scenes.py or prepare_omni_prompts.py",
                )

            # ------------------------------
            # NARRATION FILE
            # ------------------------------

            narration_file = job.get("narration_file")

            if narration_file and not Path(narration_file).exists():
                add_error(f"Missing narration_file -> {job_id}", "Run split_scenes.py")

            # ------------------------------
            # OUTPUT VIDEO
            # ------------------------------

            output_video = job.get("output_video")

            video_path = None

            if output_video:
                video_path = Path(output_video)

                if status == "completed" and not video_path.exists():
                    add_error(
                        f"Completed job missing video -> {job_id}",
                        "Run render_videos_v3.py",
                    )

                if status in ["pending", "failed"] and video_path.exists():
                    add_warning(
                        f"Video exists but status is {status} -> {job_id}",
                        "Check render_manifest.py and render_videos_v3.py",
                    )

            # ------------------------------
            # DURATION VALIDATION
            # ------------------------------

            planned_duration = job.get("duration_seconds")

            actual_duration = job.get("actual_duration_seconds")

            duration_difference = job.get("duration_difference_seconds")

            if status == "completed":
                if (
                    actual_duration is None
                    and isinstance(output_video, str)
                    and output_video
                    and video_path is not None
                    and video_path.exists()
                ):
                    media_info = job.get("media_info", {})

                    if isinstance(media_info, dict):
                        actual_duration = media_info.get("duration_seconds")

                if (
                    isinstance(planned_duration, (int, float))
                    and not isinstance(planned_duration, bool)
                    and isinstance(actual_duration, (int, float))
                    and not isinstance(actual_duration, bool)
                ):
                    duration_difference = round(actual_duration - planned_duration, 3)

                    if abs(duration_difference) > DURATION_TOLERANCE_SECONDS:
                        duration_mismatch_count += 1

                else:
                    add_warning(
                        f"{job_id}: Duration information unavailable",
                        "Check video with ffprobe and update actual_duration_seconds",
                    )

    except Exception as e:
        add_error(
            f"video_jobs.json: {e!s}", "Regenerate jobs using generate_video_jobs.py"
        )

else:
    add_error("Missing jobs/video_jobs.json", "Run generate_video_jobs.py")

# ==========================================
# OUTPUT
# ==========================================

output_dir = project_dir / "output"

required_outputs = ["movie.srt", "voiceover.txt", "movie_manifest.json"]

for output_file in required_outputs:
    path = output_dir / output_file

    if not path.exists():
        if output_file == "movie.srt":
            add_warning("Missing output file: movie.srt", "Run subtitles.py")

        elif output_file == "voiceover.txt":
            add_warning("Missing output file: voiceover.txt", "Run voiceover.py")

        elif output_file == "movie_manifest.json":
            add_warning(
                "Missing output file: movie_manifest.json", "Run movie_builder.py"
            )

if scene_count != jobs_count:
    add_warning(
        f"Scene count ({scene_count}) does not match jobs count ({jobs_count})",
        "Run generate_video_jobs.py",
    )

# ==========================================
# DURATION SUMMARY
# ==========================================

duration_warning_count = sum(
    1 for warning in warnings if "Duration mismatch" in warning
)

# ==========================================
# CHECK DURATION SYNC
# ==========================================

duration_sync = {
    "status": "PENDING",
    "reason": "Jobs unavailable",
    "fix": "Run generate_video_jobs.py",
}

if jobs_file.exists() and isinstance(globals().get("jobs"), list):
    duration_sync = validate_duration_sync(project_dir, jobs)

if duration_sync["status"] == "NOT_SYNCED":
    add_warning(f"Duration sync: {duration_sync['reason']}", duration_sync["fix"])

elif duration_sync["status"] == "PENDING":
    add_warning(
        f"Duration sync pending: {duration_sync['reason']}", duration_sync["fix"]
    )


# ==========================================
# HEALTH
# ==========================================

health = "HEALTHY"

if warnings:
    health = "WARNING"

if errors:
    health = "ERROR"

# ==========================================
# REPORT JSON
# ==========================================

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

top_fix = None

# ưu tiên lỗi

if errors:
    first_error = errors[0]

    if "FIX:" in first_error:
        top_fix = first_error.split("FIX:")[1].strip()

# nếu không có lỗi thì lấy warning đầu tiên

elif warnings:
    first_warning = warnings[0]

    if "FIX:" in first_warning:
        top_fix = first_warning.split("FIX:")[1].strip()

report = {
    "project": project_dir.name,
    "generated_at": timestamp,
    "scene_count": scene_count,
    "jobs_count": jobs_count,
    "completed_jobs": completed_jobs,
    "pending_jobs": pending_jobs,
    "rendering_jobs": rendering_jobs,
    "failed_jobs": failed_jobs,
    "health": health,
    "duration_warning_count": duration_warning_count,
    "duration_sync_status": duration_sync["status"],
    "duration_sync_reason": duration_sync["reason"],
    "duration_mismatch_count": duration_mismatch_count,
    "ready_for_final_merge": (
        len(errors) == 0
        and duration_sync["status"] == "SYNCED"
        and completed_jobs == jobs_count
        and jobs_count > 0
    ),
    "ready_for_render": (
        len(errors) == 0
        and failed_jobs == 0
        and pending_jobs == 0
        and rendering_jobs == 0
    ),
    "error_count": len(errors),
    "warning_count": len(warnings),
    "errors": errors,
    "warnings": warnings,
    "top_fix": top_fix,
}

output_dir.mkdir(exist_ok=True)

report_file = output_dir / f"qc_report_{timestamp}.json"

with open(report_file, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("QC REPORT")
print("=================================")

print(f"Project      : {project_dir.name}")

print(f"Scenes       : {scene_count}")

print(f"Jobs         : {jobs_count}")

print(f"Completed    : {completed_jobs}")

print(f"Pending      : {pending_jobs}")


print(f"Rendering    : {rendering_jobs}")

print(f"Failed       : {failed_jobs}")

print(f"Health       : {health}")

print(f"Duration Warnings : {duration_warning_count}")
print(f"Duration Sync : {duration_sync['status']}")

print(f"Duration Mismatch : {duration_mismatch_count}")

print(f"Sync Reason : {duration_sync['reason']}")
print(f"Errors       : {len(errors)}")

print(f"Warnings     : {len(warnings)}")

print(f"Report       : {report_file}")

if errors:
    print("\nERRORS:")

    for error in errors:
        print(f"❌ {error}")

if warnings:
    print("\nWARNINGS:")

    for warning in warnings:
        print(f"⚠️ {warning}")

if not errors and not warnings:
    print("\n✅ QC Passed.")

# ==========================================
# AUTO FIX LOOP
# ==========================================

SAFE_FIX_SCRIPTS = {
    "Run prepare_omni_prompts.py": "prepare_omni_prompts.py",
    "Run subtitles.py": "subtitles.py",
    "Run voiceover.py": "voiceover.py",
    "Run movie_builder.py": "movie_builder.py",
    "Run generate_video_jobs.py": "generate_video_jobs.py",
    "Run split_scenes.py": "split_scenes.py",
}

MAX_FIX_ATTEMPTS = 5

fix_attempts = 0

while top_fix and fix_attempts < MAX_FIX_ATTEMPTS:
    print("\n=================================")
    print("AUTO FIX")
    print("=================================")

    print(f"Suggested Fix:\n{top_fix}")

    script_name = SAFE_FIX_SCRIPTS.get(top_fix)

    if not script_name:
        print("\nNo automatic fix available.")

        break

    answer = input(f"\nRun {script_name} (Y/n)? ").strip().lower()

    if answer not in ["", "y"]:
        break

    print(f"\nRunning {script_name}...")

    result = subprocess.run(["py", script_name], check=False)

    print(f"\nProcess exited with code {result.returncode}")

    if result.returncode != 0:
        print("\nFix failed.")

        break

    fix_attempts += 1

    rerun = input("\nRe-run QC now? (Y/n): ").strip().lower()

    if rerun not in ["", "y"]:
        break

    print("\nRestarting QC...\n")

    subprocess.run(["py", Path(__file__).name])

    raise SystemExit(0)
