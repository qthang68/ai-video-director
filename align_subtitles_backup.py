"""Transcribe real video speech into timed SRT using faster-whisper.

Install: py -m pip install faster-whisper
Requires ffmpeg and ffprobe on PATH. Run: py align_subtitles.py
The script does not force-align narration.txt; it transcribes actual speech.
"""

# Chức năng
# Đọc output/final_video.mp4.
# Trích xuất âm thanh bằng FFmpeg.
# Nhận dạng lời thoại thực tế bằng faster-whisper.
# Tạo output/movie_aligned.srt với timestamp theo lời nói.
# Hỗ trợ tiếng Việt và tiếng Anh.
# Phát hiện trường hợp không có lời thoại.
# Tạo alignment_report.json.
# Không ghi đè movie.srt gốc.
# Cho phép chọn project và model Whisper.
# Kiểm tra thời lượng phụ đề không vượt quá video.

# ✅ 1. Giải pháp đã thực hiện
# Thay vì để faster-whisper sử dụng PyAV để đọc file WAV, mình đã sửa script để:
# FFmpeg trích xuất âm thanh PCM 16-bit, mono, 16 kHz.
# Python đọc WAV bằng thư viện chuẩn wave.
# NumPy chuyển âm thanh thành mảng float32.
# Truyền trực tiếp mảng âm thanh vào Whisper.
# Bỏ qua bước giải mã gây lỗi của PyAV.

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECTS_DIR = ROOT / "projects"
VALID_MODELS = ("tiny", "base", "small", "medium", "large-v3")
DEFAULT_MODEL = "small"
MIN_SEGMENT_SECONDS = 0.10


def select_project():
    if not PROJECTS_DIR.is_dir():
        raise RuntimeError(f"Projects directory not found: {PROJECTS_DIR}")
    projects = sorted(
        (p for p in PROJECTS_DIR.iterdir() if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not projects:
        raise RuntimeError("No projects found")
    print("\nAVAILABLE PROJECTS")
    for i, project in enumerate(projects, 1):
        print(f"{i}. {project.name}")
    while True:
        answer = input("Select project (Enter=newest, Q=quit): ").strip()
        if answer.lower() == "q":
            return None
        if not answer:
            return projects[0]
        if answer.isdigit() and 1 <= int(answer) <= len(projects):
            return projects[int(answer) - 1]
        project = next((p for p in projects if p.name == answer), None)
        if project:
            return project
        print("Invalid selection.")


def media_info(path):
    if not path.is_file() or path.stat().st_size < 1024:
        raise ValueError(f"Missing or invalid video: {path}")
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type",
        "-of",
        "json",
        str(path),
    ]
    result = subprocess.run(
        command, capture_output=True, text=True, timeout=40, check=False
    )
    if result.returncode:
        raise RuntimeError("FFprobe error: " + result.stderr.strip()[:500])
    data = json.loads(result.stdout)
    duration = float(data.get("format", {}).get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Video has invalid duration")
    streams = data.get("streams", [])
    if not any(s.get("codec_type") == "video" for s in streams):
        raise ValueError("No video stream")
    return duration, any(s.get("codec_type") == "audio" for s in streams)


def srt_time(seconds):
    ms = max(0, round(seconds * 1000))
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def clean_text(value):
    return re.sub(r"\s+", " ", value or "").strip()


def choose_model():
    print("\nWhisper models:", ", ".join(VALID_MODELS))
    while True:
        model = input(f"Model (Enter={DEFAULT_MODEL}): ").strip() or DEFAULT_MODEL
        if model in VALID_MODELS:
            return model
        print("Unsupported model.")


def run():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("FFmpeg and FFprobe must be on PATH")
    project = select_project()
    if project is None:
        return 0
    output_dir = project / "output"
    input_video = output_dir / "final_video.mp4"
    aligned_srt = output_dir / "movie_aligned.srt"
    report_path = output_dir / "alignment_report.json"
    duration, has_audio = media_info(input_video)
    if not has_audio:
        print("No audio stream in final_video.mp4; cannot align speech.")
        return 1
    model_name = choose_model()
    language = input("Language (Enter=auto, en, vi): ").strip().lower()
    if language not in ("", "en", "vi"):
        print("Invalid language selection.")
        return 1
    language = language or None
    print("\nVideo duration:", round(duration, 3), "seconds")
    print("Existing SRT will not be modified:", output_dir / "movie.srt")
    if aligned_srt.exists():
        if (
            input("movie_aligned.srt exists. Type REPLACE to overwrite: ").strip()
            != "REPLACE"
        ):
            print("Cancelled.")
            return 0
    if input("Start speech recognition? Type YES: ").strip() != "YES":
        print("Cancelled.")
        return 0

    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "Install faster-whisper: py -m pip install faster-whisper"
        ) from exc

    with tempfile.TemporaryDirectory(prefix="subtitle_align_") as directory:
        wav = Path(directory) / "audio.wav"
        command = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(input_video),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(wav),
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode or not wav.is_file():
            raise RuntimeError("Audio extraction failed: " + result.stderr[-600:])
        print("Loading Whisper model:", model_name)
        print("First use may download model weights. CPU mode selected.")
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        # Pass a decoded NumPy waveform to bypass incompatible PyAV metadata_errors.
        import wave

        import numpy as np

        with wave.open(str(wav), "rb") as reader:
            if (
                reader.getnchannels(),
                reader.getsampwidth(),
                reader.getframerate(),
            ) != (1, 2, 16000):
                raise RuntimeError(
                    "Unexpected WAV format; expected mono 16-bit PCM at 16 kHz"
                )
            audio = (
                np.frombuffer(
                    reader.readframes(reader.getnframes()), dtype="<i2"
                ).astype(np.float32)
                / 32768.0
            )
        if audio.size == 0:
            raise RuntimeError("Extracted WAV is empty")
        segments, info = model.transcribe(
            audio,
            language=language,
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
            word_timestamps=False,
        )
        cues = []
        warnings = []
        last_end = 0.0
        # The returned segments are lazy; iteration runs transcription.
        for segment in segments:
            text = clean_text(segment.text)
            if not text:
                continue
            start = max(0.0, float(segment.start))
            end = min(duration, float(segment.end))
            if not math.isfinite(start) or not math.isfinite(end):
                warnings.append("Skipped segment with invalid timestamp")
                continue
            start = max(start, last_end)
            if end - start < MIN_SEGMENT_SECONDS:
                warnings.append(f"Skipped short or overlapping segment: {text[:70]}")
                continue
            cues.append({"start": round(start, 3), "end": round(end, 3), "text": text})
            last_end = end

    report = {
        "project": project.name,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source_video": str(input_video),
        "source_duration_seconds": round(duration, 3),
        "model": model_name,
        "language": getattr(info, "language", None),
        "language_probability": getattr(info, "language_probability", None),
        "speech_segments": len(cues),
        "speech_detected": bool(cues),
        "warnings": warnings,
        "ready": bool(cues),
        "note": "Transcribed speech only; not forced alignment with narration.txt.",
        "segments": cues,
    }
    if not cues:
        report["reason"] = (
            "No speech detected; video may contain music or ambient audio only."
        )
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print("No speech detected. Existing aligned subtitle left unchanged.")
        print("Report:", report_path)
        return 1

    blocks = [
        f"{index}\n{srt_time(cue['start'])} --> {srt_time(cue['end'])}\n{cue['text']}"
        for index, cue in enumerate(cues, 1)
    ]
    output_dir.mkdir(parents=True, exist_ok=True)
    # Write both files only after transcription has succeeded.
    temp_srt = output_dir / "movie_aligned.pending.srt"
    try:
        temp_srt.write_text("\n\n".join(blocks) + "\n", encoding="utf-8-sig")
        os.replace(temp_srt, aligned_srt)
    finally:
        temp_srt.unlink(missing_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\nALIGNMENT COMPLETE")
    print("Segments:", len(cues))
    print("Language:", report["language"])
    print("Aligned SRT:", aligned_srt)
    print("Report:", report_path)
    print(
        "Review transcription before burning subtitles; recognition can contain mistakes."
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(run())
    except (
        OSError,
        ValueError,
        RuntimeError,
        json.JSONDecodeError,
        subprocess.TimeoutExpired,
    ) as exc:
        print("ERROR:", exc)
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print("Cancelled.")
        sys.exit(130)
