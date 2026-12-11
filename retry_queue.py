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

selection = input("\nSelect project (Enter=newest): ").strip()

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
        raise Exception("Project not found.")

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
# FAILED JOBS
# ==========================================

failed_jobs = [job for job in jobs if job.get("status") == "failed"]

print("\n=================================")
print("FAILED JOBS")
print("=================================\n")

if not failed_jobs:
    print("No failed jobs found.")

    raise SystemExit(0)

for idx, job in enumerate(failed_jobs, start=1):
    print(f"{idx}. {job['job_id']}")

    print(f"   Retry Count : {job.get('retry_count', 0)}")

    print(f"   Last Error  : {job.get('last_error')}")

    print()

# ==========================================
# MENU
# ==========================================

print("Options:")
print("1. Retry ALL failed jobs")
print("2. Retry ONE failed job")
print("3. Reset retry counters")
print("Q. Quit")

choice = input("\nSelect option: ").strip().upper()

# ==========================================
# RETRY ALL
# ==========================================

if choice == "1":
    changed = 0

    for job in failed_jobs:
        job["status"] = "pending"

        job["last_error"] = None

        changed += 1

    print(f"\n✅ Reset {changed} jobs.")

# ==========================================
# RETRY ONE
# ==========================================

elif choice == "2":
    selected = int(input("\nJob number: "))

    if selected < 1 or selected > len(failed_jobs):
        raise Exception("Invalid selection.")

    job = failed_jobs[selected - 1]

    job["status"] = "pending"

    job["last_error"] = None

    print(f"\n✅ Reset {job['job_id']}")

# ==========================================
# RESET COUNTERS
# ==========================================

elif choice == "3":
    count = 0

    for job in failed_jobs:
        job["retry_count"] = 0

        count += 1

    print(f"\n✅ Reset {count} retry counters.")

# ==========================================
# QUIT
# ==========================================

elif choice == "Q":
    print("\nGoodbye.")

    raise SystemExit(0)

else:
    print("\nInvalid option.")

    raise SystemExit(1)

# ==========================================
# SAVE JOBS
# ==========================================

with open(job_file, "w", encoding="utf-8") as f:
    json.dump(jobs, f, ensure_ascii=False, indent=2)

# ==========================================
# REPORT
# ==========================================

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

report_file = project_dir / "jobs" / f"retry_report_{timestamp}.json"

report = {
    "project": project_dir.name,
    "generated_at": timestamp,
    "failed_jobs": len(failed_jobs),
    "action": choice,
}

with open(report_file, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

print(f"\nSaved report:\n{report_file}")
