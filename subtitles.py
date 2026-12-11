# phiên bản subtitles.py v1.1 hoàn chỉnh với:
# ✅ Chọn project 3 cách
# ✅ Kiểm tra video_jobs.json
# ✅ Kiểm tra scene.json
# ✅ Bắt lỗi JSON
# ✅ Kiểm tra narration rỗng
# ✅ Không tạo movie.srt nếu có lỗi
# ✅ Tạo subtitle_report_<timestamp>.json
# ✅ Summary cuối chương trình

import json
from datetime import datetime
from pathlib import Path

# ==========================================
# TIME FORMATTER
# ==========================================


def seconds_to_srt_time(seconds):

    hours = int(seconds // 3600)

    minutes = int((seconds % 3600) // 60)

    secs = int(seconds % 60)

    milliseconds = int((seconds - int(seconds)) * 1000)

    return f"{hours:02d}:{minutes:02d}:{secs:02d},{milliseconds:03d}"


# ==========================================
# PROJECT SELECTION
# ==========================================

projects_dir = Path("projects")

if not projects_dir.exists():
    raise Exception("Projects folder not found.")

project_folders = sorted(
    [p for p in projects_dir.iterdir() if p.is_dir()],
    key=lambda p: p.stat().st_mtime,
    reverse=True,
)

if not project_folders:
    raise Exception("No projects found.")

print("\n=================================")
print("AVAILABLE PROJECTS")
print("=================================\n")

for idx, project in enumerate(project_folders, start=1):
    print(f"{idx}. {project.name}")

print("\nSelection Options:")
print("Enter = newest project")
print("Number = select by number")
print("Project name = exact match")

selection = input("\nSelect project: ").strip()

# ==========================================
# RESOLVE PROJECT
# ==========================================

if selection == "":
    project_dir = project_folders[0]

elif selection.isdigit():
    index = int(selection)

    if index < 1 or index > len(project_folders):
        raise Exception("Invalid project number.")

    project_dir = project_folders[index - 1]

else:
    matches = [p for p in project_folders if p.name == selection]

    if not matches:
        raise Exception(f"Project not found: {selection}")

    project_dir = matches[0]

print(f"\nUsing project:\n{project_dir.name}")

# ==========================================
# LOAD JOBS
# ==========================================

job_file = project_dir / "jobs" / "video_jobs.json"

if not job_file.exists():
    raise Exception("video_jobs.json not found.")

with open(job_file, "r", encoding="utf-8") as f:
    jobs = json.load(f)

# ==========================================
# OUTPUT
# ==========================================

output_dir = project_dir / "output"

output_dir.mkdir(exist_ok=True)

subtitle_file = output_dir / "movie.srt"

validation_errors = []

# ==========================================
# BUILD SUBTITLES
# ==========================================

current_time = 0

subtitle_index = 1

lines = []

jobs = sorted(jobs, key=lambda x: x["scene_number"])

for job in jobs:
    scene_file = Path(job["scene_json"])

    # --------------------------------------
    # FILE VALIDATION
    # --------------------------------------

    if not scene_file.exists():
        validation_errors.append(f"Missing scene.json -> {scene_file}")

        continue

    # --------------------------------------
    # JSON VALIDATION
    # --------------------------------------

    try:
        with open(scene_file, "r", encoding="utf-8") as f:
            scene_data = json.load(f)

    except Exception as e:
        validation_errors.append(f"JSON error -> {scene_file}: {e!s}")

        continue

    # --------------------------------------
    # NARRATION VALIDATION
    # --------------------------------------

    narration = scene_data.get("narration", "").strip()

    if not narration:
        validation_errors.append(f"Empty narration -> {scene_file}")

        continue

    duration = scene_data.get("duration_seconds", 10)

    start_time = current_time

    end_time = current_time + duration

    lines.append(str(subtitle_index))

    lines.append(
        f"{seconds_to_srt_time(start_time)} --> {seconds_to_srt_time(end_time)}"
    )

    lines.append(narration)

    lines.append("")

    subtitle_index += 1

    current_time = end_time

# ==========================================
# VALIDATION CHECK
# ==========================================

if validation_errors:
    print("\n=================================")
    print("SUBTITLE GENERATION ABORTED")
    print("=================================")

    for error in validation_errors:
        print(f"⚠️ {error}")

    raise SystemExit(1)

# ==========================================
# SAVE SUBTITLE
# ==========================================

with open(subtitle_file, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

# ==========================================
# SAVE REPORT
# ==========================================

report_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

report_file = output_dir / f"subtitle_report_{report_timestamp}.json"

report = {
    "project": project_dir.name,
    "subtitle_entries": subtitle_index - 1,
    "duration_seconds": current_time,
    "error_count": 0,
    "ready": True,
    "generated_at": report_timestamp,
}

with open(report_file, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("SUBTITLES CREATED")
print("=================================")

print(f"Project : {project_dir.name}")

print(f"Entries : {subtitle_index - 1}")

print(f"Duration: {current_time:.0f}s")

print(f"Output  : {subtitle_file}")

print(f"Report  : {report_file}")

print("\n✅ Subtitle file is ready.")
