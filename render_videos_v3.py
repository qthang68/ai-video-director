import json
import random
import time
from datetime import datetime
from pathlib import Path


def now():

    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ==========================================
# CONFIG
# ==========================================

MAX_RETRIES = 3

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
    project_dir = project_folders[int(selection) - 1]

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


def save_jobs():

    with open(job_file, "w", encoding="utf-8") as f:
        json.dump(jobs, f, ensure_ascii=False, indent=2)


# ==========================================
# RENDER MODE
# ==========================================

print("\n=================================")
print("RENDER MODE")
print("=================================")

print("1. Render pending jobs")
print("2. Retry failed jobs only")
print("3. Render all non-completed jobs")

mode = input("\nSelect mode: ").strip()

if mode not in ["1", "2", "3"]:
    print("\nInvalid mode.")

    raise SystemExit(1)

# --------------------------------------
# RETRY FAILED
# --------------------------------------

if mode == "2":
    reset_count = 0

    for job in jobs:
        if job.get("status") == "failed":
            job["started_at"] = None

            job["completed_at"] = None

            job["render_duration_seconds"] = None

            job["status"] = "pending"

            job["last_error"] = None

            reset_count += 1

    print(f"\nReset {reset_count} failed jobs.")

    save_jobs()

elif mode == "3":
    reset_count = 0

    for job in jobs:
        if job.get("status") in ["failed", "rendering"]:
            job["status"] = "pending"

            job["last_error"] = None

            reset_count += 1

    print(f"\nReset {reset_count} jobs.")

    save_jobs()

# ==========================================
# HELPERS
# ==========================================


# ==========================================
# MOCK RENDER
# ==========================================


def render_scene_mock(job):

    time.sleep(1)

    # 90% success
    success = random.random() < 0.9

    if not success:
        raise Exception("Mock rendering error")

    output_file = Path(job["output_video"])

    output_file.parent.mkdir(parents=True, exist_ok=True)

    with open(output_file, "w", encoding="utf-8") as f:
        f.write(f"Rendered: {job['job_id']}")

    return True


# ==========================================
# INITIALIZE JOBS
# ==========================================

for job in jobs:
    if "retry_count" not in job:
        job["retry_count"] = 0

    if "last_error" not in job:
        job["last_error"] = None

    if "started_at" not in job:
        job["started_at"] = None

    if "completed_at" not in job:
        job["completed_at"] = None

    if "render_duration_seconds" not in job:
        job["render_duration_seconds"] = None

    if "render_attempts" not in job:
        job["render_attempts"] = 0

# ==========================================
# PROCESS JOBS
# ==========================================

completed_count = 0
failed_count = 0
skipped_count = 0

for job in jobs:
    status = job.get("status", "pending")

    # --------------------------------------
    # MODE 1
    # --------------------------------------

    if mode == "1" or mode == "2":
        if status != "pending":
            skipped_count += 1

            continue

    # --------------------------------------
    # MODE 3
    # --------------------------------------

    elif mode == "3":
        if status == "completed":
            skipped_count += 1

            continue

    if job["retry_count"] >= MAX_RETRIES:
        job["status"] = "failed"

        job["completed_at"] = now()

        job["last_error"] = "Maximum retries exceeded"

        job["started_at"] = None

        job["completed_at"] = None

        job["render_duration_seconds"] = None

        failed_count += 1

        continue

    print(f"\nRendering {job['job_id']}...")

    job["status"] = "rendering"

    job["started_at"] = now()

    save_jobs()

    try:
        render_start = time.time()

        job["render_attempts"] += 1

        render_scene_mock(job)

        render_duration = round(time.time() - render_start, 2)

        job["render_duration_seconds"] = render_duration

        job["render_engine"] = "mock"

        job["status"] = "completed"

        job["completed_at"] = now()

        job["last_error"] = None

        completed_count += 1

        print(f"✅ {job['job_id']} completed")

    except Exception as e:
        job["retry_count"] += 1

        job["started_at"] = None

        job["completed_at"] = None

        job["render_duration_seconds"] = None

        job["last_error"] = str(e)

        if job["retry_count"] >= MAX_RETRIES:
            job["status"] = "failed"

            failed_count += 1

            print(f"❌ {job['job_id']} failed")

        else:
            job["status"] = "pending"

            print(f"⚠️ {job['job_id']} retry {job['retry_count']}")

    save_jobs()

# ==========================================
# REPORT
# ==========================================

output_dir = project_dir / "output"

output_dir.mkdir(exist_ok=True)

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

report_file = output_dir / f"render_report_{timestamp}.json"

report = {
    "project": project_dir.name,
    "completed": completed_count,
    "failed": failed_count,
    "skipped": skipped_count,
    "generated_at": timestamp,
}

with open(report_file, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("RENDER COMPLETE")
print("=================================")

print(f"Completed : {completed_count}")

print(f"Failed    : {failed_count}")

print(f"Skipped   : {skipped_count}")

print(f"Report    : {report_file}")
