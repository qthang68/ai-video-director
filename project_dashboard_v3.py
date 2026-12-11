import json
import os
from asyncio import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from google import genai

PROJECTS_DIR = Path("projects")


# ==========================================
# LOAD PROJECTS
# ==========================================


def load_projects():

    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)

    return sorted(
        [p for p in PROJECTS_DIR.iterdir() if p.is_dir()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


# ==========================================
# BUILD STATUS
# ==========================================


def build_project_status(project):

    total_jobs = 0

    completed_jobs = 0
    pending_jobs = 0
    rendering_jobs = 0
    failed_jobs = 0

    scenes_count = 0

    subtitle_exists = False
    voiceover_exists = False
    video_exists = False
    manifest_exists = False

    ready = False

    manifest_version = None
    render_engine = None
    ready_for_merge = False

    health = None
    error_count = 0
    warning_count = 0
    top_fix = None

    # --------------------------------------
    # SCENES
    # --------------------------------------

    scenes_dir = project / "scenes"

    if scenes_dir.exists():
        scenes_count = len([p for p in scenes_dir.iterdir() if p.is_dir()])

    # --------------------------------------
    # RENDER MANIFEST
    # --------------------------------------

    render_manifest_file = project / "output" / "render_manifest.json"

    if render_manifest_file.exists():
        try:
            with open(render_manifest_file, "r", encoding="utf-8") as f:
                render_manifest = json.load(f)

            manifest_version = render_manifest.get("manifest_version")

            render_engine = render_manifest.get("render_engine")

            ready_for_merge = render_manifest.get("ready_for_merge", False)

            total_jobs = render_manifest.get("scene_count", 0)

            completed_jobs = render_manifest.get("completed", 0)

            pending_jobs = render_manifest.get("pending", 0)

            rendering_jobs = render_manifest.get("rendering", 0)

            failed_jobs = render_manifest.get("failed", 0)

        except:
            failed_jobs += 1

    else:
        # fallback về video_jobs.json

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
    # QC REPORT
    # --------------------------------------

    output_dir = project / "output"

    qc_reports = sorted(output_dir.glob("qc_report_*.json"), reverse=True)

    if qc_reports:
        try:
            with open(qc_reports[0], "r", encoding="utf-8") as f:
                qc_report = json.load(f)

            health = qc_report.get("health")

            error_count = qc_report.get("error_count", 0)

            warning_count = qc_report.get("warning_count", 0)

            top_fix = qc_report.get("top_fix")

        except:
            pass

    # --------------------------------------
    # OUTPUT
    # --------------------------------------

    subtitle_exists = (output_dir / "movie.srt").exists()

    voiceover_exists = (output_dir / "voiceover.txt").exists()

    video_exists = (output_dir / "final_video.mp4").exists()

    manifest_file = output_dir / "movie_manifest.json"

    manifest_exists = manifest_file.exists()

    if manifest_exists:
        try:
            with open(manifest_file, "r", encoding="utf-8") as f:
                manifest = json.load(f)

            ready = manifest.get("ready_for_final_render", False)

        except:
            pass

    # --------------------------------------
    # COMPLETION
    # --------------------------------------

    completion_rate = 0

    if total_jobs > 0:
        completion_rate = round((completed_jobs / total_jobs) * 100, 1)

    # --------------------------------------
    # STATUS
    # --------------------------------------

    if ready:
        project_status = "READY"

        if ready_for_merge:
            project_status = "READY_FOR_MERGE"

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

    has_errors = (
        failed_jobs > 0
        or pending_jobs > 0
        or rendering_jobs > 0
        or not subtitle_exists
        or not voiceover_exists
        or not video_exists
        or not manifest_exists
    )

    return {
        "name": project.name,
        "project": project,
        "scenes": scenes_count,
        "total": total_jobs,
        "completed": completed_jobs,
        "pending": pending_jobs,
        "rendering": rendering_jobs,
        "failed": failed_jobs,
        "completion_rate": completion_rate,
        "subtitle": subtitle_exists,
        "voice": voiceover_exists,
        "video": video_exists,
        "manifest": manifest_exists,
        "ready": ready,
        "ready_for_merge": ready_for_merge,
        "status": project_status,
        "errors": has_errors,
        "manifest_version": manifest_version,
        "render_engine": render_engine,
        "health": health,
        "error_count": error_count,
        "warning_count": warning_count,
        "top_fix": top_fix,
    }


# ==========================================
# FILTER
# ==========================================


def match_filter(item, filter_choice):

    if filter_choice == "1":
        return True

    if filter_choice == "2":
        return item["errors"]

    if filter_choice == "3":
        return item["ready"]

    if filter_choice == "4":
        return item["status"] == "FAILED"

    if filter_choice == "5":
        return item["status"] == "RENDERING"

    if filter_choice == "6":
        return item["status"] == "PENDING"

    return True


# ==========================================
# DASHBOARD
# ==========================================


def show_dashboard(filter_choice):

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")

        return

    print("\n")

    print("=" * 150)

    print("VIDEO PROJECT DASHBOARD")

    print("=" * 150)

    print(
        f"{'PROJECT':35}"
        f"{'SCENES':>8}"
        f"{'TOTAL':>8}"
        f"{'DONE':>8}"
        f"{'%':>8}"
        f"{'PENDING':>10}"
        f"{'RENDER':>10}"
        f"{'FAILED':>10}"
        f"{'STATUS':>18}"
        f"{'READY':>10}"
    )

    print("-" * 150)

    for project in projects:
        item = build_project_status(project)

        if not match_filter(item, filter_choice):
            continue

        print(
            f"{item['name'][:35]:35}"
            f"{item['scenes']:>8}"
            f"{item['total']:>8}"
            f"{item['completed']:>8}"
            f"{item['completion_rate']:>8}"
            f"{item['pending']:>10}"
            f"{item['rendering']:>10}"
            f"{item['failed']:>10}"
            f"{item['status']:>18}"
            f"{'YES' if item['ready'] else 'NO':>10}"
        )


# ==========================================
# PROJECT DETAILS
# ==========================================


def show_project_details():

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")

        return

    print("\nProjects:\n")

    for i, project in enumerate(projects, start=1):
        print(f"{i}. {project.name}")

    try:
        choice = int(input("\nSelect project: "))

    except:
        return

    if choice < 1 or choice > len(projects):
        return

    item = build_project_status(projects[choice - 1])

    print("\n=================================")
    print("PROJECT DETAILS")
    print("=================================")

    print(f"Project      : {item['name']}")

    print(f"Scenes       : {item['scenes']}")

    print(f"Jobs         : {item['total']}")

    print(f"Completed    : {item['completed']}")

    print(f"Pending      : {item['pending']}")

    print(f"Rendering    : {item['rendering']}")

    print(f"Failed       : {item['failed']}")

    print(f"Progress     : {item['completion_rate']}%")

    print(f"Status       : {item['status']}")

    print(f"Ready        : {item['ready']}")


def show_render_health():

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")

        return

    print("\nProjects:\n")

    for i, project in enumerate(projects, start=1):
        print(f"{i}. {project.name}")

    try:
        choice = int(input("\nSelect project: "))

    except:
        return

    if choice < 1 or choice > len(projects):
        return

    project = projects[choice - 1]

    output_dir = project / "output"

    render_manifest_file = output_dir / "render_manifest.json"

    movie_manifest_file = output_dir / "movie_manifest.json"

    subtitle_file = output_dir / "movie.srt"

    voiceover_file = output_dir / "voiceover.txt"

    final_video_file = output_dir / "final_video.mp4"

    print("\n=================================")
    print("RENDER HEALTH")
    print("=================================")

    print(f"Project: {project.name}")

    print()

    print(f"Render Manifest : {'✅' if render_manifest_file.exists() else '❌'}")

    print(f"Movie Manifest  : {'✅' if movie_manifest_file.exists() else '❌'}")

    print(f"Subtitles       : {'✅' if subtitle_file.exists() else '❌'}")

    print(f"Voiceover       : {'✅' if voiceover_file.exists() else '❌'}")

    print(f"Final Video     : {'✅' if final_video_file.exists() else '❌'}")

    print()

    if render_manifest_file.exists():
        try:
            with open(render_manifest_file, "r", encoding="utf-8") as f:
                render_manifest = json.load(f)

            print(f"Render Engine   : {render_manifest.get('render_engine')}")

            print(f"Manifest Ver    : {render_manifest.get('manifest_version')}")

            print(f"Completion      : {render_manifest.get('completion_rate')}%")

            print(f"Ready Render    : {render_manifest.get('ready_for_render')}")

            print(f"Ready Merge     : {render_manifest.get('ready_for_merge')}")

            print(f"Failed Scenes   : {len(render_manifest.get('failed_scenes', []))}")

        except Exception as e:
            print(f"\nManifest Error: {e}")


def show_failed_scenes():

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")

        return

    print("\nProjects:\n")

    for i, project in enumerate(projects, start=1):
        print(f"{i}. {project.name}")

    try:
        choice = int(input("\nSelect project: "))

    except:
        return

    if choice < 1 or choice > len(projects):
        return

    project = projects[choice - 1]

    render_manifest_file = project / "output" / "render_manifest.json"

    if not render_manifest_file.exists():
        print("\nrender_manifest.json not found.")

        return

    try:
        with open(render_manifest_file, "r", encoding="utf-8") as f:
            manifest = json.load(f)

    except Exception as e:
        print(f"\nError: {e}")

        return

    failed_scenes = manifest.get("failed_scenes", [])

    print("\n=================================")
    print("FAILED SCENES")
    print("=================================")

    print(f"Project: {project.name}")

    print()

    if not failed_scenes:
        print("✅ No failed scenes.")

        return

    for scene_id in failed_scenes:
        print(f"❌ {scene_id}")

        scene_info = manifest["scenes"].get(scene_id, {})

        print(f"    Status       : {scene_info.get('status')}")

        print(f"    Retry Count  : {scene_info.get('retry_count')}")

        print(f"    Last Error   : {scene_info.get('last_error')}")

        print(f"    Video Exists : {scene_info.get('video_exists')}")

        print()


def show_render_manifest_info():

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")

        return

    print("\nProjects:\n")

    for i, project in enumerate(projects, start=1):
        print(f"{i}. {project.name}")

    try:
        choice = int(input("\nSelect project: "))

    except:
        return

    if choice < 1 or choice > len(projects):
        return

    project = projects[choice - 1]

    manifest_file = project / "output" / "render_manifest.json"

    if not manifest_file.exists():
        print("\nrender_manifest.json not found.")

        return

    try:
        with open(manifest_file, "r", encoding="utf-8") as f:
            manifest = json.load(f)

    except Exception as e:
        print(f"\nError: {e}")

        return

    print("\n=================================")
    print("RENDER MANIFEST INFO")
    print("=================================")

    print(f"Project           : {manifest.get('project')}")

    print(f"Manifest Version  : {manifest.get('manifest_version')}")

    print(f"Render Engine     : {manifest.get('render_engine')}")

    print(f"Generated At      : {manifest.get('generated_at')}")

    print()

    print(f"Scene Count       : {manifest.get('scene_count')}")

    print(f"Completed         : {manifest.get('completed')}")

    print(f"Pending           : {manifest.get('pending')}")

    print(f"Rendering         : {manifest.get('rendering')}")

    print(f"Failed            : {manifest.get('failed')}")

    print()

    print(f"Completion Rate   : {manifest.get('completion_rate')}%")

    print(f"Ready For Render  : {manifest.get('ready_for_render')}")

    print(f"Ready For Merge   : {manifest.get('ready_for_merge')}")

    print()

    failed_scenes = manifest.get("failed_scenes", [])

    print(f"Failed Scenes     : {len(failed_scenes)}")

    if failed_scenes:
        for scene in failed_scenes:
            print(f"  - {scene}")


def show_quality_status():

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")

        return

    print("\nProjects:\n")

    for i, project in enumerate(projects, start=1):
        print(f"{i}. {project.name}")

    try:
        choice = int(input("\nSelect project: "))

    except:
        return

    if choice < 1 or choice > len(projects):
        return

    project = projects[choice - 1]

    output_dir = project / "output"

    qc_reports = sorted(output_dir.glob("qc_report_*.json"), reverse=True)

    if not qc_reports:
        print("\nNo QC report found.")

        return

    latest_report = qc_reports[0]

    try:
        with open(latest_report, "r", encoding="utf-8") as f:
            report = json.load(f)

    except Exception as e:
        print(f"\nError: {e}")

        return

    print("\n=================================")
    print("QUALITY STATUS")
    print("=================================")

    print(f"Project      : {report.get('project')}")

    print(f"Health       : {report.get('health')}")

    print(f"Scenes       : {report.get('scene_count')}")

    print(f"Jobs         : {report.get('jobs_count')}")

    print(f"Errors       : {report.get('error_count')}")

    print(f"Warnings     : {report.get('warning_count')}")

    print()

    errors = report.get("errors", [])

    if errors:
        print("ERRORS:")

        for error in errors[:10]:
            print(f"❌ {error}")

    warnings = report.get("warnings", [])

    if warnings:
        print("\nWARNINGS:")

        for warning in warnings[:10]:
            print(f"⚠️ {warning}")

    if not errors and not warnings:
        print("\n✅ QC PASSED")


def show_next_step():

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")

        return

    print("\nProjects:\n")

    for i, project in enumerate(projects, start=1):
        print(f"{i}. {project.name}")

    try:
        choice = int(input("\nSelect project: "))

    except:
        return

    if choice < 1 or choice > len(projects):
        return

    project = projects[choice - 1]

    output_dir = project / "output"

    qc_reports = sorted(output_dir.glob("qc_report_*.json"), reverse=True)

    render_manifest_file = output_dir / "render_manifest.json"

    print("\n=================================")
    print("NEXT STEP")
    print("=================================")

    print(f"Project: {project.name}")

    print()

    # --------------------------------------
    # QC REPORT
    # --------------------------------------

    if qc_reports:
        try:
            with open(qc_reports[0], "r", encoding="utf-8") as f:
                report = json.load(f)

            top_fix = report.get("top_fix")

            if top_fix:
                print("Recommended Action:")

                print(top_fix)

                return

        except:
            pass

    # --------------------------------------
    # RENDER MANIFEST
    # --------------------------------------

    if render_manifest_file.exists():
        try:
            with open(render_manifest_file, "r", encoding="utf-8") as f:
                manifest = json.load(f)

            if manifest.get("failed", 0) > 0:
                print("Recommended Action:")

                print("Retry failed scenes")

                return

            if manifest.get("pending", 0) > 0:
                print("Recommended Action:")

                print("Render pending scenes")

                return

            if manifest.get("ready_for_merge", False):
                print("Recommended Action:")

                print("Ready for merge")

                return

        except:
            pass

    print("No recommendation available.")


def run_suggested_fix():

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")

        return

    print("\nProjects:\n")

    for i, project in enumerate(projects, start=1):
        print(f"{i}. {project.name}")

    try:
        choice = int(input("\nSelect project: "))

    except:
        return

    if choice < 1 or choice > len(projects):
        return

    project = projects[choice - 1]

    output_dir = project / "output"

    qc_reports = sorted(output_dir.glob("qc_report_*.json"), reverse=True)

    if not qc_reports:
        print("\nQC report not found.")

        return

    with open(qc_reports[0], "r", encoding="utf-8") as f:
        report = json.load(f)

    top_fix = report.get("top_fix")

    if not top_fix:
        print("\nNo suggested fix.")

        return

    safe_scripts = {
        "Run prepare_omni_prompts.py": "prepare_omni_prompts.py",
        "Run subtitles.py": "subtitles.py",
        "Run voiceover.py": "voiceover.py",
        "Run movie_builder.py": "movie_builder.py",
        "Run split_scenes.py": "split_scenes.py",
        "Run generate_video_jobs.py": "generate_video_jobs.py",
    }

    script_name = safe_scripts.get(top_fix)

    if not script_name:
        print(f"\nNo safe mapping for:\n{top_fix}")

        return

    print("\n=================================")
    print("RUN SUGGESTED FIX")
    print("=================================")

    print(f"Suggested Fix:\n{top_fix}")

    answer = input(f"\nRun {script_name} (Y/n)? ").strip().lower()

    if answer not in ["", "y"]:
        return

    print(f"\nRunning {script_name}...")

    result = subprocess.run(["py", script_name], check=False)

    print(f"\nProcess exited with code {result.returncode}")


def check_omni_status():

    print("\n=================================")
    print("CHECK OMNI STATUS")
    print("=================================")

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")

        return

    print("\nProjects:\n")

    for i, project in enumerate(projects, start=1):
        print(f"{i}. {project.name}")

    try:
        choice = int(input("\nSelect project: "))

    except:
        return

    if choice < 1 or choice > len(projects):
        return

    project = projects[choice - 1]

    output_dir = project / "output"

    output_dir.mkdir(exist_ok=True)

    status_file = output_dir / "omni_status.json"

    try:
        load_dotenv()

        api_key = os.getenv("GEMINI_API_KEY")

        if not api_key:
            print("\nAPI key not found.")

            return

        client = genai.Client(api_key=api_key)

        response = client.models.generate_content(
            model="gemini-omni-flash-preview", contents="hello"
        )

        status_data = {
            "model": "gemini-omni-1.2-flash",
            "status": "AVAILABLE",
            "last_check": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "next_retry": None,
            "last_error": None,
        }

        with open(status_file, "w", encoding="utf-8") as f:
            json.dump(status_data, f, ensure_ascii=False, indent=2)

        print("\nStatus : AVAILABLE")

        print("\nGemini Omni API is responding.")

        if hasattr(response, "text"):
            print(f"\nTest Response:\n{response.text}")

    except Exception as e:
        error_text = str(e)

        print("\nStatus : UNAVAILABLE")

        next_retry = None

        if "RESOURCE_EXHAUSTED" in error_text:
            print("\nQuota exhausted.")

            print("\nSuggested Action:")

            print("Wait for quota reset.")

            # mặc định 4 giờ
            next_retry_time = datetime.now() + timedelta(hours=4)

            next_retry = next_retry_time.strftime("%Y-%m-%d %H:%M:%S")

            print(f"\nNext Retry:\n{next_retry}")

        else:
            print(f"\nError:\n{error_text}")

        status_data = {
            "model": "gemini-omni-1.2-flash",
            "status": "UNAVAILABLE",
            "last_check": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "next_retry": next_retry,
            "last_error": error_text,
        }

        with open(status_file, "w", encoding="utf-8") as f:
            json.dump(status_data, f, ensure_ascii=False, indent=2)

    print(f"\nSaved:\n{status_file}")


def show_omni_retry_status():

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")

        return

    print("\nProjects:\n")

    for i, project in enumerate(projects, start=1):
        print(f"{i}. {project.name}")

    try:
        choice = int(input("\nSelect project: "))

    except:
        return

    if choice < 1 or choice > len(projects):
        return

    project = projects[choice - 1]

    status_file = project / "output" / "omni_status.json"

    if not status_file.exists():
        print("\nNo Omni status information found.")

        print("\nRun:")

        print("14. CHECK OMNI STATUS")

        return

    try:
        with open(status_file, "r", encoding="utf-8") as f:
            data = json.load(f)

    except Exception as e:
        print(f"\nError: {e}")

        return

    print("\n=================================")
    print("OMNI RETRY STATUS")
    print("=================================")

    print(f"Project      : {project.name}")

    print(f"Model        : {data.get('model')}")

    print(f"Status       : {data.get('status')}")

    print(f"Last Check   : {data.get('last_check')}")

    print(f"Next Retry   : {data.get('next_retry')}")

    print(f"Last Error   : {data.get('last_error')}")


# ==========================================
# MENU
# ==========================================


def menu():

    print("\n=================================")
    print("PROJECT DASHBOARD")
    print("=================================")

    print("1. ALL")
    print("2. ERRORS")
    print("3. READY")
    print("4. FAILED")
    print("5. RENDERING")
    print("6. PENDING")
    print("7. PROJECT DETAILS")
    print("8. RENDER HEALTH")
    print("9. FAILED SCENES")
    print("10. RENDER MANIFEST INFO")
    print("11. QUALITY STATUS")
    print("12. NEXT STEP")
    print("13. RUN SUGGESTED FIX")
    print("14. CHECK OMNI STATUS")
    print("15. OMNI RETRY STATUS")
    print("Q. QUIT")


# ==========================================
# MAIN
# ==========================================


def main():

    while True:
        menu()

        choice = input("\nSelect option: ").strip().upper()

        if choice == "Q":
            print("\nGoodbye.")

            break

        if choice == "7":
            show_project_details()

            input("\nPress ENTER...")

            continue

        if choice == "8":
            show_render_health()

            input("\nPress ENTER...")

            continue

        if choice == "9":
            show_failed_scenes()

            input("\nPress ENTER...")

            continue

        if choice == "10":
            show_render_manifest_info()

            input("\nPress ENTER...")

            continue

        if choice == "11":
            show_quality_status()

            input("\nPress ENTER...")

            continue

        if choice == "12":
            show_next_step()

            input("\nPress ENTER...")

            continue

        if choice == "13":
            run_suggested_fix()

            input("\nPress ENTER...")

            continue

        if choice == "14":
            check_omni_status()

            input("\nPress ENTER...")

            continue

        if choice == "15":
            show_omni_retry_status()

            input("\nPress ENTER...")

            continue

        if choice not in [
            "1",
            "2",
            "3",
            "4",
            "5",
            "6",
            "7",
            "8",
            "9",
            "10",
            "11",
            "12",
            "13",
            "14",
            "15",
        ]:
            continue

        show_dashboard(choice)

        input("\nPress ENTER...")


if __name__ == "__main__":
    main()
