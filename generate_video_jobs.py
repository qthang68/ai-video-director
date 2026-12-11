# bạn sẽ có generate_video_jobs.py v4.1 với:
# ✅ Chọn project 3 cách
# ✅ Kiểm tra scene.json
# ✅ Kiểm tra prompt.txt
# ✅ Kiểm tra narration.txt
# ✅ Kiểm tra file rỗng thực sự
# ✅ Kiểm tra JSON lỗi
# ✅ Kiểm tra kiểu dữ liệu
# ✅ scene_number > 0
# ✅ Duplicate scene_number
# ✅ Duplicate job_id
# ✅ Duplicate output_video
# ✅ Missing scene_number
# ✅ Backup video_jobs.json
# ✅ validation_report_<timestamp>.json
# ✅ error_count
# ✅ ready_for_render
# ✅ Tổng kết cuối chương trình


import json
import shutil
from datetime import datetime
from pathlib import Path

# ==========================================
# VALIDATION HELPERS
# ==========================================


def validate_scene_data(scene_data):

    errors = []

    required_fields = {
        "scene_number": int,
        "duration_seconds": int,
        "narration": str,
        "video_prompt": str,
    }

    for field, expected_type in required_fields.items():
        if field not in scene_data:
            errors.append(f"Missing field: {field}")

            continue

        if not isinstance(scene_data[field], expected_type):
            errors.append(f"{field} must be {expected_type.__name__}")

    scene_number = scene_data.get("scene_number")

    if isinstance(scene_number, int):
        if scene_number <= 0:
            errors.append("scene_number must be > 0")

    duration = scene_data.get("duration_seconds")

    if isinstance(duration, int):
        if duration <= 0:
            errors.append("duration_seconds must be > 0")

    return errors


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
# SCENES FOLDER
# ==========================================

scenes_dir = project_dir / "scenes"

if not scenes_dir.exists():
    print("\n⚠️ Scenes folder not found.")

    print("Run split_scenes.py first.")

    print(f"Project: {project_dir.name}")

    raise SystemExit(1)

scene_folders = sorted([p for p in scenes_dir.iterdir() if p.is_dir()])

if not scene_folders:
    raise Exception("No scene folders found.")


# ==========================================
# VALIDATION LOG
# ==========================================

validation_errors = []

jobs = []

used_scene_numbers = set()

used_job_ids = set()

used_output_files = set()


# ==========================================
# PROCESS SCENES
# ==========================================

for scene_folder in scene_folders:
    scene_file = scene_folder / "scene.json"

    prompt_file = scene_folder / "prompt.txt"

    narration_file = scene_folder / "narration.txt"

    # --------------------------------------
    # FILE EXISTS CHECK
    # --------------------------------------

    if not scene_file.exists():
        validation_errors.append(f"Missing scene.json -> {scene_folder}")

        continue

    if not prompt_file.exists():
        validation_errors.append(f"Missing prompt.txt -> {scene_folder}")

        continue

    if not narration_file.exists():
        validation_errors.append(f"Missing narration.txt -> {scene_folder}")

        continue

    # --------------------------------------
    # EMPTY FILE CHECK
    # --------------------------------------

    with open(prompt_file, "r", encoding="utf-8") as f:
        prompt_content = f.read().strip()

    if not prompt_content:
        validation_errors.append(f"Empty prompt.txt -> {prompt_file}")

        continue

    with open(narration_file, "r", encoding="utf-8") as f:
        narration_content = f.read().strip()

    if not narration_content:
        validation_errors.append(f"Empty narration.txt -> {narration_file}")

        continue

    # --------------------------------------
    # LOAD JSON
    # --------------------------------------

    try:
        with open(scene_file, "r", encoding="utf-8") as f:
            scene_data = json.load(f)

    except json.JSONDecodeError as e:
        validation_errors.append(
            f"Invalid JSON -> {scene_file} (line {e.lineno}, col {e.colno})"
        )

        continue

    except Exception as e:
        validation_errors.append(f"Read error -> {scene_file}: {e!s}")

        continue

    # --------------------------------------
    # DATA VALIDATION
    # --------------------------------------

    data_errors = validate_scene_data(scene_data)

    if data_errors:
        for error in data_errors:
            validation_errors.append(f"{scene_file.name}: {error}")

        continue

    # --------------------------------------
    # CONTENT VALIDATION
    # --------------------------------------

    narration = scene_data.get("narration", "").strip()

    video_prompt = scene_data.get("video_prompt", "").strip()

    if not narration:
        validation_errors.append(f"{scene_file.name}: narration empty")

        continue

    if not video_prompt:
        validation_errors.append(f"{scene_file.name}: video_prompt empty")

        continue

    # --------------------------------------
    # SCENE NUMBER
    # --------------------------------------

    scene_number = scene_data["scene_number"]

    if scene_number in used_scene_numbers:
        validation_errors.append(
            f"Duplicate scene_number: {scene_number} -> {scene_file}"
        )

        continue

    used_scene_numbers.add(scene_number)

    # --------------------------------------
    # JOB ID
    # --------------------------------------

    job_id = f"scene_{scene_number:03d}"

    if job_id in used_job_ids:
        validation_errors.append(f"Duplicate job_id: {job_id}")

        continue

    used_job_ids.add(job_id)

    # --------------------------------------
    # OUTPUT FILE
    # --------------------------------------

    output_video = str(scene_folder / "video.mp4")

    if output_video in used_output_files:
        validation_errors.append(f"Duplicate output file: {output_video}")

        continue

    used_output_files.add(output_video)

    # --------------------------------------
    # CREATE JOB
    # --------------------------------------

    job = {
        "job_id": job_id,
        "status": "pending",
        "scene_number": scene_number,
        "scene_reference": scene_data.get("scene_reference", ""),
        "scene_goal": scene_data.get("scene_goal", ""),
        "duration_seconds": scene_data.get("duration_seconds", 10),
        "prompt_file": str(prompt_file),
        "narration_file": str(narration_file),
        "scene_json": str(scene_file),
        "output_video": output_video,
    }

    jobs.append(job)

# ==========================================
# MISSING SCENE CHECK
# ==========================================

if used_scene_numbers:
    sorted_numbers = sorted(used_scene_numbers)

    expected_numbers = set(range(min(sorted_numbers), max(sorted_numbers) + 1))

    missing_numbers = expected_numbers - set(sorted_numbers)

    for number in sorted(missing_numbers):
        validation_errors.append(f"Missing scene_number: {number}")

        # ==========================================
# JOB DIRECTORY
# ==========================================

jobs_dir = project_dir / "jobs"

jobs_dir.mkdir(exist_ok=True)

job_file = jobs_dir / "video_jobs.json"

# ==========================================
# FILE CONFLICT
# ==========================================

if job_file.exists():
    print("\n⚠️ video_jobs.json already exists")

    print("\n1. Overwrite")

    print("2. Backup then overwrite")

    print("3. Cancel")

    choice = input("\nSelect option: ").strip()

    # --------------------------------------
    # OVERWRITE
    # --------------------------------------

    if choice == "1":
        print("\n🗑 Overwriting existing video_jobs.json")

    # --------------------------------------
    # BACKUP
    # --------------------------------------

    elif choice == "2":
        backup_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        backup_file = jobs_dir / f"video_jobs_backup_{backup_timestamp}.json"

        shutil.copy2(job_file, backup_file)

        print(f"\n📦 Backup created:\n{backup_file}")

    # --------------------------------------
    # CANCEL
    # --------------------------------------

    else:
        print("\nOperation cancelled.")

        raise SystemExit(0)

# ==========================================
# SAVE JOB FILE
# ==========================================

with open(job_file, "w", encoding="utf-8") as f:
    json.dump(jobs, f, ensure_ascii=False, indent=2)

print(f"\n✅ Saved jobs file:\n{job_file}")

# ==========================================
# SAVE VALIDATION REPORT
# ==========================================

report_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

validation_report_file = jobs_dir / f"validation_report_{report_timestamp}.json"

report = {
    "project": project_dir.name,
    "total_scenes": len(scene_folders),
    "valid_jobs": len(jobs),
    "error_count": len(validation_errors),
    "ready_for_render": len(validation_errors) == 0,
    "generated_at": report_timestamp,
    "errors": validation_errors,
}

with open(validation_report_file, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("VIDEO JOBS CREATED")
print("=================================")

print(f"Project      : {project_dir.name}")

print(f"Total Scenes : {len(scene_folders)}")

print(f"Valid Jobs   : {len(jobs)}")

print(f"Errors       : {len(validation_errors)}")

print(f"Ready Render : {len(validation_errors) == 0}")

print(f"Jobs File    : {job_file}")

print(f"Report File  : {validation_report_file}")

# ==========================================
# VALIDATION WARNINGS
# ==========================================

if validation_errors:
    print("\n=================================")
    print("VALIDATION WARNINGS")
    print("=================================")

    for error in validation_errors:
        print(f"⚠️ {error}")

else:
    print("\n✅ No validation errors.")

# ==========================================
# FINAL STATUS
# ==========================================

if len(validation_errors) == 0:
    print("\n🚀 Project is READY FOR RENDER.")

else:
    print("\n⚠️ Fix validation errors before rendering.")
