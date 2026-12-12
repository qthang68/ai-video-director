import hashlib
import json
import os
import subprocess
import sys
from asyncio import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from google import genai

from publish_guard import assess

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

    approval = get_human_review_status(project)

    publish = build_publish_readiness(project)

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
        "human_review": approval["human_review"],
        "reviewer": approval["reviewer"],
        "approved_at": approval["approved_at"],
        "approval_valid": approval["approval_valid"],
        "final_status": approval["final_status"],
        "publish_status": publish["final_status"],
        "next_action": publish["next_action"],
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


def build_publish_overview():

    projects = load_projects()

    overview = {
        "total_projects": len(projects),
        "published": 0,
        "ready_for_publish": 0,
        "not_ready": 0,
        "human_review_pending": 0,
        "human_review_approved": 0,
        "human_review_expired": 0,
        "projects": [],
    }

    for project in projects:
        try:
            readiness = build_publish_readiness(project)

            status = readiness.get("final_status", "NOT_READY")

            human_review = readiness.get("human_review", "PENDING")

            approval_valid = readiness.get("approval_valid", False)

        except Exception as e:
            status = "NOT_READY"
            human_review = "PENDING"
            approval_valid = False

            print(f"Warning: {project.name}: {e}")

        # ----------------------------------
        # PUBLISH STATUS
        # ----------------------------------

        if status == "PUBLISHED":
            overview["published"] += 1

        elif status == "READY_FOR_PUBLISH":
            overview["ready_for_publish"] += 1

        else:
            overview["not_ready"] += 1

        # ----------------------------------
        # HUMAN REVIEW STATUS
        # ----------------------------------

        if human_review == "APPROVED" and approval_valid:
            overview["human_review_approved"] += 1

        elif human_review == "EXPIRED":
            overview["human_review_expired"] += 1

        else:
            overview["human_review_pending"] += 1

        # ----------------------------------
        # PROJECT DETAILS
        # ----------------------------------

        overview["projects"].append(
            {
                "name": project.name,
                "publish_status": status,
                "human_review": human_review,
                "approval_valid": approval_valid,
            }
        )

    return overview


def show_publish_overview():

    overview = build_publish_overview()

    print("\n=========================================")
    print("PUBLISH OVERVIEW")
    print("=========================================")

    print(f"Total Projects       : {overview['total_projects']}")

    print()

    print(f"Published            : {overview['published']}")

    print(f"Ready For Publish    : {overview['ready_for_publish']}")

    print(f"Not Ready            : {overview['not_ready']}")

    print()

    print(f"Human Review Approved: {overview['human_review_approved']}")

    print(f"Human Review Pending : {overview['human_review_pending']}")

    print(f"Human Review Expired : {overview['human_review_expired']}")

    print("\n=========================================")

    total = overview["total_projects"]

    if total > 0:
        published_rate = round(overview["published"] / total * 100, 1)

        ready_rate = round(overview["ready_for_publish"] / total * 100, 1)

        print(f"Published Rate       : {published_rate}%")

        print(f"Ready Rate           : {ready_rate}%")

    print("=========================================")
    print("\nPROJECT PUBLISH STATUS")
    print("=========================================")

    for item in overview["projects"]:
        print()

        print(f"Project      : {item['name']}")

        print(f"Publish      : {item['publish_status']}")

        print(f"Human Review : {item['human_review']}")

        print(f"Approval     : {item['approval_valid']}")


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

    # ==========================================
    # PUBLISH OVERVIEW
    # ==========================================

    show_publish_overview()

    print()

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
        f"{'HUMAN REVIEW':>15}"
        f"{'FINAL STATUS':>20}"
        f"{'PUBLISH':>20}"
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
            f"{item['ready']!s:>8}"
            f"{item.get('human_review', 'PENDING'):>15}"
            f"{item.get('final_status', 'NOT_APPROVED'):>20}"
            f"{item.get('publish_status', 'NOT_READY'):>20}"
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

    print("\nFINAL MOVIE APPROVAL")

    print(f"Human Review : {item.get('human_review', 'PENDING')}")

    print(f"Reviewer     : {item.get('reviewer') or 'N/A'}")

    print(f"Approved At  : {item.get('approved_at') or 'N/A'}")

    print(f"Approval Valid: {item.get('approval_valid', False)}")

    print(f"Final Status : {item.get('final_status', 'NOT_APPROVED')}")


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
    print("16. FINAL MOVIE APPROVAL")
    print("17. PUBLISH READINESS")
    print("18. PUBLISH HISTORY")
    print("19. PUBLISH OVERVIEW")
    print("20. PROJECT CONTROL CENTER SUMMARY")
    print("Q. QUIT")


def get_human_review_status(project):

    output_dir = project / "output"

    approval_file = output_dir / "final_movie_approval.json"

    video_file = output_dir / "movie_complete.mp4"

    result = {
        "human_review": "PENDING",
        "reviewer": None,
        "approved_at": None,
        "technical_qc": None,
        "final_status": "NOT_APPROVED",
        "approval_valid": False,
        "reason": None,
    }

    if not approval_file.is_file():
        result["reason"] = "Approval report not found"
        return result

    if not video_file.is_file():
        result["reason"] = "Final video not found"
        return result

    try:
        with open(approval_file, "r", encoding="utf-8") as f:
            approval = json.load(f)

        result["reviewer"] = approval.get("reviewer")

        result["approved_at"] = approval.get("approved_at")

        result["technical_qc"] = approval.get("technical_qc")

        if approval.get("project") != project.name:
            result["reason"] = "Project mismatch"
            return result

        if approval.get("human_review") != "APPROVED":
            result["reason"] = "Human review not approved"
            return result

        expected_hash = approval.get("video_sha256")

        if not expected_hash:
            result["reason"] = "Missing video SHA256"
            return result

        sha256 = hashlib.sha256()

        with open(video_file, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                sha256.update(chunk)

        current_hash = sha256.hexdigest()

        if current_hash != expected_hash:
            result["human_review"] = "EXPIRED"

            result["reason"] = "Video changed after approval"

            return result

        result["human_review"] = "APPROVED"

        result["approval_valid"] = True

        result["final_status"] = "READY_FOR_PUBLISH"

    except (OSError, ValueError, TypeError) as e:
        result["reason"] = str(e)

    return result


def show_final_movie_approval():

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")
        return

    print("\nAVAILABLE PROJECTS")

    for index, project in enumerate(projects, start=1):
        print(f"{index}. {project.name}")

    selection = input("\nSelect project: ").strip()

    if not selection.isdigit():
        print("Invalid selection.")
        return

    index = int(selection)

    if not 1 <= index <= len(projects):
        print("Invalid project number.")
        return

    project = projects[index - 1]

    approval = get_human_review_status(project)

    print("\n=================================")
    print("FINAL MOVIE APPROVAL")
    print("=================================")

    print(f"Project       : {project.name}")

    print(f"Technical QC  : {approval['technical_qc']}")

    print(f"Human Review  : {approval['human_review']}")

    print(f"Reviewer      : {approval['reviewer']}")

    print(f"Approved At   : {approval['approved_at']}")

    print(f"Approval Valid: {approval['approval_valid']}")

    print(f"Final Status  : {approval['final_status']}")

    if approval["reason"]:
        print(f"\nReason: {approval['reason']}")

    if approval["approval_valid"]:
        print("\nFinal movie is approved.")

        return

    print("\nHuman review is required.")

    answer = input("\nRun final_qc_approval.py? (y/N): ").strip().lower()

    if answer != "y":
        return

    script_file = Path(__file__).resolve().parent / "final_qc_approval.py"

    if not script_file.is_file():
        print("Approval script not found.")
        return

    print("\nStarting Human Review...")

    subprocess.run(
        [sys.executable, str(script_file)], cwd=script_file.parent, check=False
    )

    updated = get_human_review_status(project)

    print("\nUpdated Status:", updated["final_status"])


def build_publish_readiness(project):

    output_dir = project / "output"

    result = {
        "project": project.name,
        "render": "UNKNOWN",
        "pipeline_qc": "UNKNOWN",
        "final_movie": "MISSING",
        "final_qc": "UNKNOWN",
        "human_review": "PENDING",
        "approval_valid": False,
        "final_status": "NOT_READY",
        "next_action": None,
    }

    # ======================================
    # RENDER MANIFEST
    # ======================================

    manifest_file = output_dir / "render_manifest.json"

    if manifest_file.is_file():
        try:
            with open(manifest_file, "r", encoding="utf-8") as f:
                manifest = json.load(f)

            total = manifest.get("scene_count", 0)

            completed = manifest.get("completed", 0)

            failed = manifest.get("failed", 0)

            if (
                total > 0
                and completed == total
                and failed == 0
                and manifest.get("ready_for_merge") is True
            ):
                result["render"] = "COMPLETED"

            else:
                result["render"] = "INCOMPLETE"

        except (OSError, ValueError, TypeError):
            result["render"] = "ERROR"

    # ======================================
    # PIPELINE QC
    # ======================================

    qc_reports = sorted(
        output_dir.glob("qc_report_*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    if qc_reports:
        try:
            with open(qc_reports[0], "r", encoding="utf-8") as f:
                qc = json.load(f)

            if qc.get("project") != project.name:
                result["pipeline_qc"] = "ERROR"

            else:
                result["pipeline_qc"] = qc.get("health", "UNKNOWN")

        except (OSError, ValueError, TypeError):
            result["pipeline_qc"] = "ERROR"

    # ======================================
    # FINAL MOVIE
    # ======================================

    movie_file = output_dir / "movie_complete.mp4"

    if movie_file.is_file():
        try:
            if movie_file.stat().st_size > 1024:
                result["final_movie"] = "AVAILABLE"

        except OSError:
            result["final_movie"] = "ERROR"

    # ======================================
    # FINAL MOVIE QC
    # ======================================

    final_reports = sorted(
        output_dir.glob("final_movie_qc_*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    if final_reports:
        try:
            with open(final_reports[0], "r", encoding="utf-8") as f:
                final_qc = json.load(f)

            if final_qc.get("project") != project.name:
                result["final_qc"] = "ERROR"

            elif (
                final_qc.get("technical_pass") is True
                and final_qc.get("error_count") == 0
            ):
                result["final_qc"] = "PASS"

            else:
                result["final_qc"] = "FAIL"

            if (
                movie_file.is_file()
                and final_reports[0].stat().st_mtime_ns < movie_file.stat().st_mtime_ns
            ):
                result["final_qc"] = "STALE"

        except (OSError, ValueError, TypeError):
            result["final_qc"] = "ERROR"

    # ======================================
    # HUMAN REVIEW
    # ======================================

    approval = get_human_review_status(project)

    result["human_review"] = approval.get("human_review", "PENDING")

    result["approval_valid"] = approval.get("approval_valid", False)

    # ======================================
    # PUBLISH READINESS
    # ======================================

    if result["render"] != "COMPLETED":
        result["next_action"] = "Complete video rendering"

    elif result["pipeline_qc"] != "HEALTHY":
        result["next_action"] = "Run qc_report.py"

    elif result["final_movie"] != "AVAILABLE":
        result["next_action"] = "Run ffmpeg_final.py"

    elif result["final_qc"] != "PASS":
        result["next_action"] = "Run final_movie_qc.py"

    elif not result["approval_valid"]:
        result["next_action"] = "Complete Human Review"

    else:
        result["final_status"] = "READY_FOR_PUBLISH"

        result["next_action"] = "Publish final video"

    guard = assess(project)

    result["final_status"] = guard["final_status"]

    result["platform"] = guard.get("platform")

    result["published_at"] = guard.get("published_at")

    result["publication_reference"] = guard.get("publication_reference")

    if guard["final_status"] == "PUBLISHED":
        result["next_action"] = "Video already published"

    elif guard["final_status"] == "READY_FOR_PUBLISH":
        result["next_action"] = "Publish final video"

    else:
        result["next_action"] = (
            guard["errors"][0] if guard["errors"] else "Complete publish requirements"
        )

    result["video_integrity"] = guard["checks"]["video_integrity"]

    result["qc_freshness"] = guard["checks"]["qc_freshness"]

    result["publish_blockers"] = guard["errors"]

    if guard["final_status"] != "READY_FOR_PUBLISH":
        result["final_status"] = "NOT_READY"

        if guard["errors"]:
            result["next_action"] = guard["errors"][0]

    return result


def show_publish_readiness():

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")
        return

    print("\n=================================")
    print("AVAILABLE PROJECTS")
    print("=================================")

    for index, project in enumerate(projects, start=1):
        print(f"{index}. {project.name}")

    selection = input("\nSelect project (Enter=newest, Q=quit): ").strip()

    if selection.lower() == "q":
        return

    if not selection:
        project = projects[-1]

    elif selection.isdigit():
        index = int(selection)

        if not 1 <= index <= len(projects):
            print("\nInvalid project number.")
            return

        project = projects[index - 1]

    else:
        matches = [p for p in projects if p.name == selection]

        if not matches:
            print("\nProject not found.")
            return

        project = matches[0]

    try:
        readiness = build_publish_readiness(project)

    except (OSError, ValueError, TypeError, KeyError) as e:
        print(f"\nFailed to check publish readiness: {e}")
        return

    print("\n=================================")
    print("PUBLISH READINESS")
    print("=================================")

    print(f"Project        : {readiness['project']}")

    print()

    print(f"Render         : {readiness['render']}")

    print(f"Pipeline QC    : {readiness['pipeline_qc']}")

    print(f"Final Movie    : {readiness['final_movie']}")

    print(f"Final QC       : {readiness['final_qc']}")

    print(f"Human Review   : {readiness['human_review']}")

    print(f"Approval Valid : {readiness['approval_valid']}")

    print("Video Integrity:", readiness["video_integrity"])

    print("QC Freshness:", readiness["qc_freshness"])

    print("\n=================================")

    print(f"FINAL STATUS   : {readiness['final_status']}")

    print("=================================")

    print(f"Platform       : {readiness.get('platform') or 'N/A'}")

    print(f"Published At   : {readiness.get('published_at') or 'N/A'}")

    print(f"Published URL  : {readiness.get('publication_reference') or 'N/A'}")

    next_action = readiness.get("next_action")

    if next_action:
        print("\nNEXT ACTION:")
        print(next_action)

    else:
        print("\nNo further action required.")

    print("\n=================================")


def show_publish_history():

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")
        return

    print("\n=================================")
    print("AVAILABLE PROJECTS")
    print("=================================")

    for index, project in enumerate(projects, start=1):
        print(f"{index}. {project.name}")

    selection = input("\nSelect project (Enter=newest, Q=quit): ").strip()

    if selection.lower() == "q":
        return

    if not selection:
        project = max(projects, key=lambda p: p.stat().st_mtime)

    elif selection.isdigit():
        index = int(selection)

        if not 1 <= index <= len(projects):
            print("\nInvalid project number.")
            return

        project = projects[index - 1]

    else:
        project = next((p for p in projects if p.name == selection), None)

        if project is None:
            print("\nProject not found.")
            return

    # ======================================
    # PUBLISH HISTORY
    # ======================================

    output_dir = project / "output"

    history_file = output_dir / "publish_history.json"

    print("\n=================================")
    print("PUBLISH HISTORY")
    print("=================================")

    print(f"Project: {project.name}")

    if not history_file.is_file():
        print("\nNo publication history found.")
        print("Status: NOT_PUBLISHED")

        return

    try:
        with open(history_file, "r", encoding="utf-8") as f:
            history = json.load(f)

    except (OSError, json.JSONDecodeError) as e:
        print(f"\nCannot read publish history: {e}")
        return

    if not isinstance(history, list):
        print("\nInvalid publish history format.")
        return

    if not history:
        print("\nPublication history is empty.")
        return

    # ======================================
    # CURRENT VIDEO SHA256
    # ======================================

    video_file = output_dir / "movie_complete.mp4"

    current_hash = None

    if video_file.is_file():
        try:
            sha256 = hashlib.sha256()

            with open(video_file, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    sha256.update(chunk)

            current_hash = sha256.hexdigest()

        except OSError as e:
            print(f"\nVideo hash error: {e}")

    # ======================================
    # DISPLAY HISTORY
    # ======================================

    valid_records = [
        record
        for record in history
        if isinstance(record, dict)
        and record.get("project") == project.name
        and record.get("event") == "PUBLISH_RECORDED"
    ]

    if not valid_records:
        print("\nNo valid publication records.")
        return

    valid_records.sort(key=lambda record: record.get("recorded_at", ""), reverse=True)

    print(f"\nTotal Records: {len(valid_records)}")

    for index, record in enumerate(valid_records, start=1):
        recorded_hash = record.get("video_sha256")

        if not current_hash:
            version_status = "UNKNOWN"

        elif recorded_hash == current_hash:
            version_status = "CURRENT_VERSION"

        else:
            version_status = "OLDER_VERSION"

        print("\n---------------------------------")

        print(f"Record       : {index}")

        print(f"Platform     : {record.get('platform') or 'N/A'}")

        print(f"Recorded At  : {record.get('recorded_at') or 'N/A'}")

        print(f"Recorded By  : {record.get('recorded_by') or 'N/A'}")

        print(f"URL / ID     : {record.get('publication_reference') or 'N/A'}")

        print(f"Video Version: {version_status}")

        print(f"SHA256       : {recorded_hash or 'N/A'}")

    print("\n=================================")
    print("END OF PUBLISH HISTORY")
    print("=================================")


def build_control_center_summary(project):

    # ======================================
    # PROJECT STATUS
    # ======================================

    project_status = build_project_status(
        project
    )

    # ======================================
    # PUBLISH READINESS
    # ======================================

    publish_status = build_publish_readiness(
        project
    )

    # ======================================
    # BUILD SUMMARY
    # ======================================

    summary = {

        "project": project.name,

        "scenes": project_status.get(
            "scenes", 0
        ),

        "total": project_status.get(
            "total", 0
        ),

        "completed": project_status.get(
            "completed", 0
        ),

        "pending": project_status.get(
            "pending", 0
        ),

        "rendering": project_status.get(
            "rendering", 0
        ),

        "failed": project_status.get(
            "failed", 0
        ),

        "completion_rate": project_status.get(
            "completion_rate", 0
        ),

        "render_engine": project_status.get(
            "render_engine"
        ),

        "pipeline_health": project_status.get(
            "health"
        ),

        "error_count": project_status.get(
            "error_count", 0
        ),

        "warning_count": project_status.get(
            "warning_count", 0
        ),

        "top_fix": project_status.get(
            "top_fix"
        ),

        "final_movie": publish_status.get(
            "final_movie", "MISSING"
        ),

        "final_qc": publish_status.get(
            "final_qc", "UNKNOWN"
        ),

        "human_review": publish_status.get(
            "human_review", "PENDING"
        ),

        "approval_valid": publish_status.get(
            "approval_valid", False
        ),

        "publish_status": publish_status.get(
            "final_status", "NOT_READY"
        ),

        "next_action": publish_status.get(
            "next_action"
        ),

        "video_integrity": publish_status.get(
            "video_integrity", "UNKNOWN"
        ),

        "qc_freshness": publish_status.get(
            "qc_freshness", "UNKNOWN"
        ),

        "platform": publish_status.get(
            "platform"
        ),

        "published_at": publish_status.get(
            "published_at"
        )
    }

    return summary

def show_control_center_summary():

    projects = load_projects()

    if not projects:
        print("\nNo projects found.")
        return

    print("\n=========================================")
    print("AVAILABLE PROJECTS")
    print("=========================================")

    for index, project in enumerate(projects, start=1):
        print(f"{index}. {project.name}")

    selection = input(
        "\nSelect project (Enter=newest, Q=quit): "
    ).strip()

    if selection.lower() == "q":
        return

    if not selection:

        project = max(
            projects,
            key=lambda p: p.stat().st_mtime
        )

    elif selection.isdigit():

        index = int(selection)

        if not 1 <= index <= len(projects):
            print("\nInvalid project number.")
            return

        project = projects[index - 1]

    else:

        project = next(
            (
                p for p in projects
                if p.name == selection
            ),
            None
        )

        if project is None:
            print("\nProject not found.")
            return

    try:

        summary = build_control_center_summary(
            project
        )

    except Exception as e:

        print(
            f"\nControl Center Error: {e}"
        )

        return

    print("\n=========================================")
    print("PROJECT CONTROL CENTER")
    print("=========================================")

    print(f"Project: {summary['project']}")

    # ======================================
    # RENDER STATUS
    # ======================================

    print("\n-----------------------------------------")
    print("RENDER STATUS")
    print("-----------------------------------------")

    print(f"Total Scenes       : {summary['total']}")
    print(f"Completed          : {summary['completed']}")
    print(f"Pending            : {summary['pending']}")
    print(f"Rendering          : {summary['rendering']}")
    print(f"Failed             : {summary['failed']}")

    print(
        f"Completion         : "
        f"{summary['completion_rate']}%"
    )

    print(
        f"Render Engine      : "
        f"{summary['render_engine'] or 'UNKNOWN'}"
    )

    # ======================================
    # PIPELINE QUALITY
    # ======================================

    print("\n-----------------------------------------")
    print("PIPELINE QUALITY")
    print("-----------------------------------------")

    print(
        f"Health             : "
        f"{summary['pipeline_health'] or 'UNKNOWN'}"
    )

    print(
        f"Errors             : "
        f"{summary['error_count']}"
    )

    print(
        f"Warnings           : "
        f"{summary['warning_count']}"
    )

    if summary["top_fix"]:

        print(
            f"Suggested Fix      : "
            f"{summary['top_fix']}"
        )

    # ======================================
    # FINAL MOVIE
    # ======================================

    print("\n-----------------------------------------")
    print("FINAL MOVIE")
    print("-----------------------------------------")

    print(
        f"Final Video        : "
        f"{summary['final_movie']}"
    )

    print(
        f"Technical QC       : "
        f"{summary['final_qc']}"
    )

    print(
        f"Human Review       : "
        f"{summary['human_review']}"
    )

    print(
        f"Approval Valid     : "
        f"{summary['approval_valid']}"
    )

    print(
        f"Video Integrity    : "
        f"{summary['video_integrity']}"
    )

    print(
        f"QC Freshness       : "
        f"{summary['qc_freshness']}"
    )

    # ======================================
    # PUBLISH STATUS
    # ======================================

    print("\n-----------------------------------------")
    print("PUBLISH STATUS")
    print("-----------------------------------------")

    print(
        f"Status             : "
        f"{summary['publish_status']}"
    )

    if summary["platform"]:

        print(
            f"Platform           : "
            f"{summary['platform']}"
        )

    if summary["published_at"]:

        print(
            f"Published At       : "
            f"{summary['published_at']}"
        )

    print("\n-----------------------------------------")
    print("NEXT RECOMMENDED ACTION")
    print("-----------------------------------------")

    print(
        summary["next_action"]
        or "No action available."
    )

    print("\n=========================================")
    print("END OF CONTROL CENTER SUMMARY")
    print("=========================================")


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

        if choice == "16":
            show_final_movie_approval()

            input("\nPress ENTER...")

            continue

        if choice == "17":
            show_publish_readiness()

            input("\nPress ENTER...")

            continue

        if choice == "18":
            show_publish_history()

            input("\nPress ENTER...")

            continue

        if choice == "19":
            show_publish_overview()

            input("\nPress ENTER...")

            continue

        if choice == "20":
            show_control_center_summary()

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
            "16",
            "17",
            "18",
            "19",
            "20",
        ]:
            continue

        show_dashboard(choice)

        input("\nPress ENTER...")


if __name__ == "__main__":
    main()
