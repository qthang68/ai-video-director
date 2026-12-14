"""Add scenes 002-010 to an existing Future Earth 2050 project without API calls.
Usage: py extend_future_earth.py --project future_earth_2050
"""

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCENES = [
    (
        2,
        "Clean Energy Sunrise",
        "Show a solar and wind energy landscape powering the city.",
        'A seamless cinematic documentary shot of a coastal clean-energy park in 2050. Solar canopies glisten in warm sunrise light; elegant offshore wind turbines turn slowly beyond a green shoreline. A slow forward drone glide, photorealistic materials, stable geometry, one location, no text, no logos, no cuts. Calm English narrator: "Clean energy now powers our homes, streets, and shared future." Soft wind and subtle cinematic ambience.',
    ),
    (
        3,
        "The Living Streets",
        "Explore green pedestrian-centered transport.",
        'Cinematic street-level tracking shot through a welcoming sustainable city in 2050. Tree-lined pedestrian boulevards, quiet electric trams and cyclists, rooftop gardens above, warm natural morning light. Smooth continuous camera motion, realistic people at a distance, one coherent location, no text, no cuts. Calm English narrator: "Streets are designed for people, nature, and cleaner journeys." Gentle city ambience.',
    ),
    (
        4,
        "Vertical Forests",
        "Reveal biodiversity integrated into architecture.",
        'Photorealistic documentary drone glide alongside a sophisticated residential tower covered with thriving vertical gardens and rooftop trees. Birds pass in the distance, sunlight filters through leaves, city skyline consistent with a coastal sustainable metropolis in 2050. Smooth one-shot movement, plausible architecture, no text or cuts. Calm English narrator: "Buildings breathe with greenery, bringing wildlife closer to everyday life." Natural ambient sound.',
    ),
    (
        5,
        "Water for Tomorrow",
        "Show resilient water management.",
        'A continuous cinematic aerial shot above an urban wetland and elegant water recycling gardens in a coastal future city. Clear streams, native plants, rainwater channels and walkways integrate naturally with sustainable buildings. Golden daylight, realistic hydrology, smooth camera, no overlays or cuts. Calm English narrator: "Every drop of water is protected, reused, and valued." Soft water ambience.',
    ),
    (
        6,
        "Food Grown Nearby",
        "Introduce urban agriculture.",
        'Premium documentary shot gliding through a sunlit rooftop greenhouse overlooking the same green coastal metropolis. Rows of vegetables, automated irrigation, careful human-scale design and abundant natural light. Photorealistic, gentle continuous camera movement, no text or cuts. Calm English narrator: "Fresh food grows closer to home, using less land and fewer resources." Subtle greenhouse ambience.',
    ),
    (
        7,
        "Homes That Adapt",
        "Show comfortable efficient future homes.",
        'A cinematic continuous tracking shot through a bright sustainable apartment with passive cooling, natural wood, indoor plants and a panoramic view of the green city in 2050. Sunlight shifts gently across realistic surfaces. Sophisticated practical design, no holographic text, no cuts. Calm English narrator: "Our homes adapt to the climate while keeping life comfortable." Quiet room ambience.',
    ),
    (
        8,
        "Nature Returns",
        "Show restored urban biodiversity.",
        'A graceful documentary drone glide above a restored coastal mangrove park bordering the future city. Healthy wetlands, birds, boardwalks, green skyline in the distance and soft afternoon sunlight. Photorealistic ecology, smooth one-shot camera, no text or cuts. Calm English narrator: "Nature returns as cities make room for thriving ecosystems." Birds and coastal wind.',
    ),
    (
        9,
        "Communities Together",
        "Highlight inclusive public spaces.",
        'Cinematic slow steadicam move across a welcoming public plaza in a sustainable coastal city of 2050. Shaded community gardens, accessible walkways, families at a distance and quiet electric transit. Realistic architecture, warm late-afternoon lighting, one continuous shot, no text or cuts. Calm English narrator: "Technology matters most when it helps communities thrive together." Soft city ambience.',
    ),
    (
        10,
        "A Hopeful Horizon",
        "Close with a coherent aerial vista.",
        'Breathtaking photorealistic documentary finale: a smooth rising drone shot over the same sustainable coastal metropolis toward the glowing ocean at sunset. Green skyscrapers, rooftop forests, electric trains and offshore wind turbines form a plausible unified skyline. One elegant continuous shot, golden light, no text, no logos, no cuts. Calm English narrator: "The future of Earth is a choice we begin making today." Gentle uplifting cinematic ambience.',
    ),
]


def main(name):
    if Path(name).name != name:
        raise ValueError("Use a project directory name")
    project = (ROOT / "projects" / name).resolve()
    if project.parent != (ROOT / "projects").resolve() or not project.is_dir():
        raise ValueError("Project not found")
    jobs_file = project / "jobs" / "video_jobs.json"
    jobs = json.loads(jobs_file.read_text(encoding="utf-8"))
    if not isinstance(jobs, list) or not any(
        j.get("job_id") == "scene_001" for j in jobs if isinstance(j, dict)
    ):
        raise ValueError("Expected existing scene_001 job")
    if any(
        (project / "scenes" / f"scene_{n:03d}").exists()
        or any(j.get("job_id") == f"scene_{n:03d}" for j in jobs if isinstance(j, dict))
        for n in range(2, 11)
    ):
        raise FileExistsError("Some scenes 002-010 already exist; nothing changed")
    backup = jobs_file.with_name(
        "video_jobs_before_extension_"
        + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        + ".json"
    )
    shutil.copy2(jobs_file, backup)
    created = []
    try:
        for number, title, goal, prompt in SCENES:
            ident = f"scene_{number:03d}"
            folder = project / "scenes" / ident
            folder.mkdir(parents=True, exist_ok=False)
            created.append(folder)
            narration = prompt.split('Calm English narrator: "', 1)[1].split('"', 1)[0]
            (folder / "omni_prompt.txt").write_text(prompt + "\n", encoding="utf-8")
            (folder / "prompt.txt").write_text(goal + "\n", encoding="utf-8")
            (folder / "narration.txt").write_text(narration + "\n", encoding="utf-8")
            (folder / "scene.json").write_text(
                json.dumps(
                    {
                        "scene_number": number,
                        "title": title,
                        "scene_goal": goal,
                        "duration_seconds": 10,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            base = Path("projects") / name / "scenes" / ident
            jobs.append(
                {
                    "job_id": ident,
                    "status": "pending",
                    "scene_number": number,
                    "scene_reference": title,
                    "scene_goal": goal,
                    "duration_seconds": 10,
                    "prompt_file": str(base / "prompt.txt"),
                    "narration_file": str(base / "narration.txt"),
                    "scene_json": str(base / "scene.json"),
                    "output_video": str(base / "video.mp4"),
                    "retry_count": 0,
                    "render_attempts": 0,
                    "last_error": None,
                    "actual_duration_seconds": None,
                    "duration_difference_seconds": None,
                }
            )
        tmp = jobs_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(jobs, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(jobs_file)
    except Exception:
        for folder in created:
            shutil.rmtree(folder)
        raise
    print("Created 9 pending scenes; scene_001 untouched. API requests: 0")
    print("Backup:", backup)
    print("Run renderer manifest refresh or QC to update dashboard summary.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="future_earth_2050")
    main(parser.parse_args().project)
