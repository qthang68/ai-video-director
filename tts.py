import json
from datetime import datetime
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
    matches = [p for p in project_folders if p.name == selection]

    if not matches:
        raise Exception("Project not found.")

    project_dir = matches[0]

# ==========================================
# FILES
# ==========================================

output_dir = project_dir / "output"

voiceover_txt = output_dir / "voiceover.txt"

voiceover_mp3 = output_dir / "voiceover.mp3"

# ==========================================
# VALIDATION
# ==========================================

if not voiceover_txt.exists():
    raise Exception(f"Missing {voiceover_txt}")

script = voiceover_txt.read_text(encoding="utf-8").strip()

if not script:
    raise Exception("voiceover.txt is empty.")

# ==========================================
# MOCK TTS
# ==========================================

# Placeholder only.
# Later replace with:
# Gemini TTS
# Azure Speech
# ElevenLabs

voiceover_mp3.write_bytes(b"VOICEOVER_PLACEHOLDER")

# ==========================================
# REPORT
# ==========================================

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

report = {
    "project": project_dir.name,
    "tts_engine": "mock",
    "source_text": str(voiceover_txt),
    "output_audio": str(voiceover_mp3),
    "generated_at": timestamp,
    "ready": True,
}

report_file = output_dir / f"tts_report_{timestamp}.json"

with open(report_file, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("TTS COMPLETE")
print("=================================")

print(f"Project : {project_dir.name}")

print(f"Audio   : {voiceover_mp3}")

print(f"Report  : {report_file}")
