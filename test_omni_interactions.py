import base64
import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise RuntimeError("GEMINI_API_KEY not found")

from google.genai import types

client = genai.Client(
    api_key=api_key, http_options=types.HttpOptions(api_version="v1beta")
)

prompt_file = Path(
    "projects/artificial_intelligence_20261209_134447/scenes/scene_001/omni_prompt.txt"
)

if not prompt_file.is_file():
    raise FileNotFoundError(prompt_file)

prompt = prompt_file.read_text(encoding="utf-8").strip()

if not prompt:
    raise ValueError("Prompt is empty")

print("Submitting video request...")

interaction = client.interactions.create(
    model="gemini-omni-1.2-flash",
    input=prompt,
    response_format={
        "type": "video",
        "duration": "10s",
        "aspect_ratio": "16:9",
        "resolution": "720p",
    },
)

print("Response received")

print("Interaction ID:", getattr(interaction, "id", None))

video = getattr(interaction, "output_video", None)

if video is None:
    print("Video not available in initial response")
    print(interaction)
else:
    video_data = getattr(video, "data", None)

    if video_data:
        output_file = prompt_file.parent / "video_real_test.mp4"

        output_file.write_bytes(base64.b64decode(video_data))

        print("Video saved:", output_file)
    else:
        print("Video returned without inline data")
        print(video)
