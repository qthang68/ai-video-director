"""C3.3 FFprobe MP4 validation. Read-only, fail-closed, no render/API calls."""
from __future__ import annotations
import json
import math
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

@dataclass
class MP4Validation:
    valid: bool
    errors: list[str] = field(default_factory=list)
    duration_seconds: float = 0.0
    width: int = 0
    height: int = 0
    video_codec: str = ''
    has_audio: bool = False


def validate_mp4(path: str | Path, *, require_audio: bool = False,
                 min_duration: float = 0.1, min_width: int = 1,
                 min_height: int = 1, ffprobe: str | None = None) -> MP4Validation:
    p = Path(path)
    errors = []
    if p.suffix.lower() != '.mp4' or not p.is_file() or p.stat().st_size == 0:
        return MP4Validation(False, ['Missing, empty, or non-MP4 file'])
    executable = ffprobe or shutil.which('ffprobe')
    if not executable:
        return MP4Validation(False, ['FFprobe unavailable'])
    try:
        proc = subprocess.run([executable, '-v', 'error', '-show_entries',
            'format=duration:stream=codec_type,codec_name,width,height', '-of', 'json', str(p)],
            capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            return MP4Validation(False, ['FFprobe rejected media'])
        data = json.loads(proc.stdout)
        streams = data.get('streams', [])
        videos = [s for s in streams if s.get('codec_type') == 'video']
        audio = any(s.get('codec_type') == 'audio' for s in streams)
        if not videos:
            errors.append('Missing video stream')
        video = videos[0] if videos else {}
        width, height = int(video.get('width') or 0), int(video.get('height') or 0)
        codec = str(video.get('codec_name') or '')
        try:
            duration = float(data.get('format', {}).get('duration', 0))
        except (ValueError, TypeError):
            duration = 0.0
        if not math.isfinite(duration) or duration < min_duration:
            errors.append('Invalid duration')
        if width < min_width or height < min_height:
            errors.append('Invalid resolution')
        if not codec:
            errors.append('Missing video codec')
        if require_audio and not audio:
            errors.append('Missing required audio')
        return MP4Validation(not errors, errors, duration, width, height, codec, audio)
    except (OSError, ValueError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        return MP4Validation(False, [f'Probe failure: {type(exc).__name__}'])
