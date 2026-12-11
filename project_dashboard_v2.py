import json
from pathlib import Path

# ==========================================
# CONFIG
# ==========================================

PROJECTS_DIR = Path("projects")

# ==========================================
# LOAD PROJECTS
# ==========================================


def load_projects():

    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)

    projects = sorted(
        [p for p in PROJECTS_DIR.iterdir() if p.is_dir()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    return projects


# ==========================================
# GET PROJECT STATUS
# ==========================================


def get_project_status(project):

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
    # OUTPUT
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
    # ERRORS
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

    return {
        "project": project,
        "scenes_count": scenes_count,
        "total_jobs": total_jobs,
        "completed_jobs": completed_jobs,
        "pending_jobs": pending_jobs,
        "rendering_jobs": rendering_jobs,
        "failed_jobs": failed_jobs,
        "subtitle_exists": subtitle_exists,
        "voiceover_exists": voiceover_exists,
        "video_exists": video_exists,
        "manifest_exists": manifest_exists,
        "ready": ready,
        "project_status": project_status,
        "has_errors": has_errors,
    }


# ==========================================
# FILTER
# ==========================================


def should_display(status, filter_choice):

    if filter_choice == "1":
        return True

    if filter_choice == "2":
        return status["has_errors"]

    if filter_choice == "3":
        return status["ready"]

    if filter_choice == "4":
        return status["project_status"] == "FAILED"

    if filter_choice == "5":
        return status["project_status"] == "RENDERING"

    if filter_choice == "6":
        return status["project_status"] == "PENDING"

    return True


# ==========================================
# DISPLAY DASHBOARD
# ==========================================


def display_dashboard(filter_choice):

    projects = load_projects()

    print("\n")
    print("=" * 170)
    print("VIDEO PROJECT DASHBOARD")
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

    displayed = 0

    for project in projects:
        status = get_project_status(project)

        if not should_display(status, filter_choice):
            continue

        displayed += 1

        print(
            f"{project.name[:35]:35}"
            f"{status['scenes_count']:>8}"
            f"{status['total_jobs']:>8}"
            f"{status['completed_jobs']:>8}"
            f"{status['pending_jobs']:>10}"
            f"{status['rendering_jobs']:>10}"
            f"{status['failed_jobs']:>10}"
            f"{status['project_status']:>14}"
            f"{'YES' if status['subtitle_exists'] else 'NO':>8}"
            f"{'YES' if status['voiceover_exists'] else 'NO':>8}"
            f"{'YES' if status['video_exists'] else 'NO':>8}"
            f"{'YES' if status['manifest_exists'] else 'NO':>10}"
            f"{'YES' if status['ready'] else 'NO':>10}"
        )

    print("-" * 170)

    print(f"Displayed Projects: {displayed}")

    print(f"Total Projects    : {len(projects)}")


# ==========================================
# MAIN MENU
# ==========================================


def main():

    while True:
        print("\n=================================")
        print("PROJECT DASHBOARD MENU")
        print("=================================")

        print("1. ALL")
        print("2. ERRORS")
        print("3. READY")
        print("4. FAILED")
        print("5. RENDERING")
        print("6. PENDING")
        print("Q. QUIT")

        choice = input("\nSelect option: ").strip().upper()

        if choice == "Q":
            print("\nGoodbye.")

            break

        if choice not in ["1", "2", "3", "4", "5", "6"]:
            print("\nInvalid option.")

            continue

        display_dashboard(choice)

        input("\nPress ENTER to continue...")


# ==========================================
# ENTRY POINT
# ==========================================

if __name__ == "__main__":
    main()
