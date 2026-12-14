"""Scene-aware Alignment v2.1. New outputs only; preserve all prior SRT/report files."""
# Đây là module độc lập, không thay thế scene_align_v2.py.
# ✅ 2. Những cải tiến
# Chức năng	v2.1
# Nhận dạng bằng Whisper small	✅
# Xử lý từng scene riêng biệt	✅
# Sử dụng narration.txt chuẩn	✅
# Căn chỉnh thời điểm giọng đọc	✅
# Đối chiếu thời lượng phim cuối	✅
# Giới hạn phụ đề trong scene	✅
# Không ghi đè file cũ	✅
# Báo cáo chi tiết từng scene	✅

import json
import math
import subprocess
import sys
import tempfile
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel

from merge_videos import probe
from video_version_manager import selected

ROOT = Path(__file__).resolve().parent
FPS = 30


def srt_time(seconds):
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def run(project_name="future_earth_2050", model_name="small"):
    project = ROOT / "projects" / project_name
    output = project / "output"
    movie = output / "final_video.mp4"
    target = output / "movie_scene_aligned_v2_1.srt"
    report_path = output / "scene_alignment_report_v2_1.json"
    if target.exists() or report_path.exists():
        raise RuntimeError("v2.1 output already exists. Refusing to overwrite.")
    if not movie.is_file():
        raise RuntimeError("Missing final_video.mp4")
    jobs = json.loads(
        (project / "jobs" / "video_jobs.json").read_text(encoding="utf-8")
    )
    jobs = sorted(jobs, key=lambda x: x["scene_number"])
    if not jobs or [j["scene_number"] for j in jobs] != list(range(1, len(jobs) + 1)):
        raise RuntimeError("Scene numbering is not contiguous")
    duration = probe(movie)["duration"]
    # Use normalized frame proportions, reconciled to actual final duration.
    frame_counts = []
    for job in jobs:
        source = project / "scenes" / job["job_id"] / selected(project, job["job_id"])
        frame_counts.append(max(1, round(probe(source)["duration"] * FPS)))
    total_frames = sum(frame_counts)
    boundaries = [0.0]
    cumulative = 0
    for count in frame_counts:
        cumulative += count
        boundaries.append(duration * cumulative / total_frames)
    boundaries[-1] = duration
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    cues, details = [], []
    with tempfile.TemporaryDirectory(prefix="scene_align_v21_") as tmp:
        for index, job in enumerate(jobs):
            scene = job["job_id"]
            begin, finish = boundaries[index : index + 2]
            script = (
                (project / "scenes" / scene / "narration.txt")
                .read_text(encoding="utf-8")
                .strip()
            )
            if not script:
                raise RuntimeError(f"{scene}: missing narration")
            wav = Path(tmp) / "speech.wav"
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-ss",
                    f"{begin:.6f}",
                    "-i",
                    str(movie),
                    "-t",
                    f"{finish - begin:.6f}",
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-c:a",
                    "pcm_s16le",
                    str(wav),
                ],
                check=True,
            )
            with wave.open(str(wav), "rb") as stream:
                if (
                    stream.getnchannels(),
                    stream.getsampwidth(),
                    stream.getframerate(),
                ) != (1, 2, 16000):
                    raise RuntimeError("Unexpected WAV format")
                audio = (
                    np.frombuffer(
                        stream.readframes(stream.getnframes()), dtype="<i2"
                    ).astype(np.float32)
                    / 32768.0
                )
            segments, _ = model.transcribe(
                audio,
                language="en",
                beam_size=5,
                vad_filter=True,
                condition_on_previous_text=False,
            )
            recognized = list(segments)
            if not recognized:
                raise RuntimeError(f"{scene}: no speech detected; no output written")
            start = max(begin, begin + min(float(x.start) for x in recognized))
            end = min(finish, duration, begin + max(float(x.end) for x in recognized))
            if not (math.isfinite(start) and math.isfinite(end) and end > start):
                raise RuntimeError(f"{scene}: invalid speech timestamps")
            cues.append((start, end, script))
            details.append(
                {
                    "scene": scene,
                    "boundary_start": round(begin, 3),
                    "boundary_end": round(finish, 3),
                    "subtitle_start": round(start, 3),
                    "subtitle_end": round(end, 3),
                    "recognized": " ".join(x.text.strip() for x in recognized),
                    "expected": script,
                }
            )
    srt = (
        "\n\n".join(
            f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{text}"
            for i, (a, b, text) in enumerate(cues, 1)
        )
        + "\n"
    )
    report = {
        "project": project_name,
        "version": "2.1",
        "generated_at": datetime.now().isoformat(),
        "final_video_duration_seconds": duration,
        "scene_count": len(jobs),
        "boundary_method": "normalized-frame-proportions-scaled-to-final-duration",
        "ready_for_review": True,
        "scene_details": details,
    }
    # Exclusive creation: never overwrite either old or new outputs.
    with target.open("x", encoding="utf-8-sig") as stream:
        stream.write(srt)
    with report_path.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, ensure_ascii=False)
    print("SCENE ALIGNMENT V2.1 COMPLETE")
    print("Subtitle:", target)
    print("Report:", report_path)
    print("Final boundary:", round(boundaries[-1], 3))


if __name__ == "__main__":
    try:
        run(sys.argv[1] if len(sys.argv) > 1 else "future_earth_2050")
    except Exception as exc:
        print("ERROR:", exc)
        sys.exit(1)
