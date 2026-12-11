import json
import time
from pathlib import Path

# ==========================================
# PROJECT SELECTION
# ==========================================

projects_dir = Path("projects")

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

selection = input("\nSelect project (Enter=newest): ").strip()

if selection == "":
    project_dir = project_folders[0]

elif selection.isdigit():
    project_dir = project_folders[int(selection) - 1]

else:
    project_dir = next(p for p in project_folders if p.name == selection)

# ==========================================
# LOAD JOBS
# ==========================================

job_file = project_dir / "jobs" / "video_jobs.json"

if not job_file.exists():
    raise Exception("video_jobs.json not found.")

with open(job_file, "r", encoding="utf-8") as f:
    jobs = json.load(f)

# ==========================================
# PROCESS JOBS
# ==========================================

completed = 0

for job in jobs:
    if job["status"] != "pending":
        continue

    print(f"\nRendering {job['job_id']}...")

    job["status"] = "rendering"

    output_file = Path(job["output_video"])

    output_file.parent.mkdir(parents=True, exist_ok=True)

    # --------------------------------------
    # MOCK RENDER
    # --------------------------------------

    time.sleep(1)

    with open(output_file, "w", encoding="utf-8") as video:
        video.write(f"Mock video for {job['job_id']}")

    # --------------------------------------
    # COMPLETE
    # --------------------------------------

    job["status"] = "completed"

    completed += 1

    print(f"✅ {job['job_id']} completed")

# ==========================================
# SAVE JOB STATUS
# ==========================================

with open(job_file, "w", encoding="utf-8") as f:
    json.dump(jobs, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("RENDER COMPLETE")
print("=================================")

print(f"Project      : {project_dir.name}")

print(f"New renders  : {completed}")

print(f"Jobs file    : {job_file}")
