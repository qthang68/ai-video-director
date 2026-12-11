import json
from datetime import datetime
from pathlib import Path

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
# FILES
# ==========================================

jobs_file = project_dir / "jobs" / "video_jobs.json"

output_dir = project_dir / "output"

subtitle_file = output_dir / "movie.srt"

voiceover_file = output_dir / "voiceover.txt"

merged_video_file = output_dir / "final_video.mp4"

# ==========================================
# VALIDATION
# ==========================================

validation_errors = []

required_files = [jobs_file, subtitle_file, voiceover_file, merged_video_file]

for file_path in required_files:
    if not file_path.exists():
        validation_errors.append(f"Missing file -> {file_path}")

# ==========================================
# JOB STATS
# ==========================================

total_jobs = 0

completed_jobs = 0
pending_jobs = 0
rendering_jobs = 0
failed_jobs = 0

video_files = []

# ==========================================
# LOAD JOBS
# ==========================================

if jobs_file.exists():
    try:
        with open(jobs_file, "r", encoding="utf-8") as f:
            jobs = json.load(f)

        total_jobs = len(jobs)

        for job in jobs:
            status = job.get("status", "unknown")

            if status == "completed":
                completed_jobs += 1

            elif status == "pending":
                pending_jobs += 1

            elif status == "rendering":
                rendering_jobs += 1

            else:
                failed_jobs += 1

            video_files.append(
                {
                    "job_id": job.get("job_id"),
                    "status": status,
                    "output_video": job.get("output_video"),
                }
            )

    except Exception as e:
        validation_errors.append(f"video_jobs.json read error: {e!s}")

# ==========================================
# CHECK VIDEO FILES
# ==========================================

for item in video_files:
    video_path = Path(item["output_video"])

    item["exists"] = video_path.exists()

    if not video_path.exists():
        validation_errors.append(f"Missing rendered video -> {video_path}")

final_video_exists = merged_video_file.exists()


# ==========================================
# READY STATUS
# ==========================================

ready_for_final_render = (
    len(validation_errors) == 0
    and total_jobs > 0
    and completed_jobs == total_jobs
    and final_video_exists
)

# ==========================================
# MANIFEST
# ==========================================

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

manifest = {
    "project": project_dir.name,
    "generated_at": timestamp,
    "total_jobs": total_jobs,
    "completed_jobs": completed_jobs,
    "pending_jobs": pending_jobs,
    "rendering_jobs": rendering_jobs,
    "failed_jobs": failed_jobs,
    "subtitle_file": str(subtitle_file),
    "voiceover_file": str(voiceover_file),
    "video_file": str(merged_video_file),
    "video_files": video_files,
    "ready_for_final_render": ready_for_final_render,
    "error_count": len(validation_errors),
    "errors": validation_errors,
    "final_video_exists": final_video_exists,
}

# ==========================================
# SAVE MANIFEST
# ==========================================

manifest_file = output_dir / "movie_manifest.json"

with open(manifest_file, "w", encoding="utf-8") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("MOVIE BUILDER")
print("=================================")

print(f"Project          : {project_dir.name}")

print(f"Total Jobs       : {total_jobs}")

print(f"Completed Jobs   : {completed_jobs}")

print(f"Pending Jobs     : {pending_jobs}")

print(f"Rendering Jobs   : {rendering_jobs}")

print(f"Failed Jobs      : {failed_jobs}")

print(f"Final Video      : {final_video_exists}")

print(f"Errors           : {len(validation_errors)}")

print(f"Ready For Render : {ready_for_final_render}")

print(f"Manifest         : {manifest_file}")

if validation_errors:
    print("\nVALIDATION WARNINGS:")

    for error in validation_errors:
        print(f"⚠️ {error}")

else:
    print("\n✅ Project ready for final render.")
