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
# LOAD JOBS
# ==========================================

job_file = project_dir / "jobs" / "video_jobs.json"

if not job_file.exists():
    raise Exception("video_jobs.json not found.")

with open(job_file, "r", encoding="utf-8") as f:
    jobs = json.load(f)

# ==========================================
# COLLECT VIDEOS
# ==========================================

completed_videos = []
validation_errors = []

for job in jobs:
    if job.get("status") != "completed":
        validation_errors.append(f"{job['job_id']} not completed")

        continue

    video_file = Path(job["output_video"])

    if not video_file.exists():
        validation_errors.append(f"Missing video: {video_file}")

        continue

    completed_videos.append(video_file)

# ==========================================
# MERGE VALIDATION
# ==========================================

if validation_errors:
    print("\n=================================")
    print("MERGE ABORTED")
    print("=================================")

    print("\nVideo merge cannot continue.")

    print("\nValidation errors detected:")

    for error in validation_errors:
        print(f"⚠️ {error}")

    raise SystemExit(1)

if not completed_videos:
    print("\nNo completed videos found.")

    raise SystemExit(1)
# ==========================================
# CREATE OUTPUT
# ==========================================

output_dir = project_dir / "output"

output_dir.mkdir(exist_ok=True)

final_video = output_dir / "final_video.mp4"

# ==========================================
# MOCK MERGE
# ==========================================

with open(final_video, "w", encoding="utf-8") as f:
    f.write(f"Project: {project_dir.name}\n\n")

    f.write("Merged video sequence:\n\n")

    f.writelines(f"{video}\n" for video in completed_videos)

# ==========================================
# MERGE REPORT
# ==========================================

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

merge_report = {
    "project": project_dir.name,
    "generated_at": timestamp,
    "total_jobs": len(jobs),
    "merged_videos": len(completed_videos),
    "error_count": len(validation_errors),
    "ready_for_real_merge": len(validation_errors) == 0,
    "errors": validation_errors,
}

merge_report_file = output_dir / f"merge_report_{timestamp}.json"

with open(merge_report_file, "w", encoding="utf-8") as f:
    json.dump(merge_report, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("MERGE COMPLETE")
print("=================================")

print(f"Project       : {project_dir.name}")

print(f"Total Jobs    : {len(jobs)}")

print(f"Merged Videos : {len(completed_videos)}")

print(f"Errors        : {len(validation_errors)}")

print(f"Final Video   : {final_video}")

print(f"Merge Report  : {merge_report_file}")

if validation_errors:
    print("\nMERGE WARNINGS:")

    for error in validation_errors:
        print(f"⚠️ {error}")

else:
    print("\n✅ Ready for real FFmpeg merge.")
