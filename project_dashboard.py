import json
from pathlib import Path

# ==========================================
# PROJECTS
# ==========================================

projects_dir = Path("projects")

if not projects_dir.exists():
    raise Exception("Projects folder not found.")

projects = sorted(
    [p for p in projects_dir.iterdir() if p.is_dir()],
    key=lambda p: p.stat().st_mtime,
    reverse=True,
)

if not projects:
    raise Exception("No projects found.")

# ==========================================
# FILTER
# ==========================================

print("\n=================================")
print("VIDEO PROJECT DASHBOARD")
print("=================================")

print("\nFilter Options:")

print("1. Show ALL projects")
print("2. Show projects with ERRORS")
print("3. Show READY projects")
print("4. Show FAILED projects")
print("5. Show RENDERING projects")
print("6. Show PENDING projects")

filter_choice = input("\nSelect filter (Enter=ALL): ").strip()

if filter_choice == "":
    filter_choice = "1"

print("\n")

# ==========================================
# TABLE HEADER
# ==========================================

print("=" * 170)

print(
    f"{'PROJECT':35}"
    f"{'SCENES':>8}"
    f"{'TOTAL':>8}"
    f"{'DONE':>8}"
    f"{'PENDING':>10}"
    f"{'RENDER':>10}"
    f"{'FAILED':>10}"
    f"{'STATUS':>14}"
    f"{'SRT':>8}"
    f"{'VOICE':>8}"
    f"{'VIDEO':>8}"
    f"{'MANIFEST':>10}"
    f"{'READY':>10}"
)

print("-" * 170)

displayed_projects = 0

# ==========================================
# PROJECT LOOP
# ==========================================

for project in projects:
    scenes_count = 0

    total_jobs = 0

    completed_jobs = 0
    pending_jobs = 0
    rendering_jobs = 0
    failed_jobs = 0

    subtitle_exists = False
    voiceover_exists = False
    video_exists = False
    manifest_exists = False

    ready = False

    # --------------------------------------
    # SCENES
    # --------------------------------------

    scenes_dir = project / "scenes"

    if scenes_dir.exists():
        scenes_count = len([p for p in scenes_dir.iterdir() if p.is_dir()])

    # --------------------------------------
    # JOBS
    # --------------------------------------

    jobs_file = project / "jobs" / "video_jobs.json"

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

        except:
            failed_jobs += 1

    # --------------------------------------
    # OUTPUT FILES
    # --------------------------------------

    output_dir = project / "output"

    subtitle_exists = (output_dir / "movie.srt").exists()

    voiceover_exists = (output_dir / "voiceover.txt").exists()

    video_exists = (output_dir / "final_video.mp4").exists()

    manifest_file = output_dir / "movie_manifest.json"

    manifest_exists = manifest_file.exists()

    # --------------------------------------
    # MANIFEST
    # --------------------------------------

    if manifest_exists:
        try:
            with open(manifest_file, "r", encoding="utf-8") as f:
                manifest = json.load(f)

            ready = manifest.get("ready_for_final_render", False)

        except:
            ready = False

    # --------------------------------------
    # STATUS
    # --------------------------------------

    if ready:
        project_status = "READY"

    elif failed_jobs > 0:
        project_status = "FAILED"

    elif rendering_jobs > 0:
        project_status = "RENDERING"

    elif pending_jobs > 0:
        project_status = "PENDING"

    else:
        project_status = "INCOMPLETE"

    # --------------------------------------
    # ERROR CHECK
    # --------------------------------------

    has_errors = False

    if failed_jobs > 0:
        has_errors = True

    if pending_jobs > 0:
        has_errors = True

    if rendering_jobs > 0:
        has_errors = True

    if not subtitle_exists:
        has_errors = True

    if not voiceover_exists:
        has_errors = True

    if not video_exists:
        has_errors = True

    if not manifest_exists:
        has_errors = True

    # --------------------------------------
    # FILTERS
    # --------------------------------------

    if filter_choice == "2":
        if not has_errors:
            continue

    elif filter_choice == "3":
        if not ready:
            continue

    elif filter_choice == "4":
        if project_status != "FAILED":
            continue

    elif filter_choice == "5":
        if project_status != "RENDERING":
            continue

    elif filter_choice == "6":
        if project_status != "PENDING":
            continue

    displayed_projects += 1

    # --------------------------------------
    # DISPLAY
    # --------------------------------------

    print(
        f"{project.name[:35]:35}"
        f"{scenes_count:>8}"
        f"{total_jobs:>8}"
        f"{completed_jobs:>8}"
        f"{pending_jobs:>10}"
        f"{rendering_jobs:>10}"
        f"{failed_jobs:>10}"
        f"{project_status:>14}"
        f"{'YES' if subtitle_exists else 'NO':>8}"
        f"{'YES' if voiceover_exists else 'NO':>8}"
        f"{'YES' if video_exists else 'NO':>8}"
        f"{'YES' if manifest_exists else 'NO':>10}"
        f"{'YES' if ready else 'NO':>10}"
    )

# ==========================================
# FOOTER
# ==========================================

print("-" * 170)

print(f"Displayed Projects: {displayed_projects}")

print(f"Total Projects    : {len(projects)}")

print("\nLegend:")

print("DONE       = completed jobs")
print("PENDING    = waiting for render")
print("RENDERING  = currently rendering")
print("FAILED     = failed jobs")
print("READY      = ready_for_final_render")
