"""Phase 0: real FFmpeg movie-merge integration tests on temporary clips.

This validates FFmpeg concat/output behavior. It does NOT invoke the app's
Movie Studio merge function because its callable interface was not supplied.
No AI API calls and no writes to the project's real projects/ directory.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
pytestmark = pytest.mark.skipif(
    not FFMPEG or not FFPROBE,
    reason="FFmpeg and FFprobe must be available on PATH",
)

COLORS = (("scene_001", "red"), ("scene_002", "green"), ("scene_003", "blue"))


def run_command(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=40)
    assert result.returncode == 0, (
        f"Command failed: {args!r}\n{result.stderr[-2500:]}"
    )
    return result.stdout


def create_clip(path, color):
    path.parent.mkdir(parents=True, exist_ok=True)
    run_command([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=160x120:r=10:d=1",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=16000:duration=1",
        "-shortest", "-c:v", "mpeg4", "-q:v", "3", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "16000", "-ac", "1", str(path),
    ])


def probe(path):
    return json.loads(run_command([
        FFPROBE, "-v", "error", "-show_entries",
        "format=duration:stream=codec_type,width,height", "-of", "json", str(path),
    ]))


def merge_clips(paths, output):
    if not paths:
        raise ValueError("No scenes to merge")
    for path in paths:
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Missing scene MP4: {path}")
    # Paths are local temporary paths; escaping avoids concat-list parsing errors.
    listfile = output.parent / "concat_list.txt"
    lines = []
    for path in paths:
        absolute = path.resolve().as_posix().replace("'", "'\\''")
        lines.append(f"file '{absolute}'")
    listfile.write_text("\n".join(lines) + "\n", encoding="utf-8")
    run_command([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat",
        "-safe", "0", "-i", str(listfile), "-c", "copy", str(output),
    ])
    assert output.is_file() and output.stat().st_size > 0
    return output


def sample_rgb(path, seconds):
    # Decode a single pixel from a selected moment to verify actual clip order.
    result = subprocess.run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-ss", str(seconds),
        "-i", str(path), "-frames:v", "1", "-vf", "scale=1:1",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], capture_output=True, timeout=30)
    assert result.returncode == 0 and len(result.stdout) >= 3, result.stderr.decode(errors="replace")
    return result.stdout[:3]


@pytest.fixture
def clips(tmp_path):
    project = tmp_path / "project_A"
    paths = []
    for scene, color in COLORS:
        path = project / "scenes" / scene / "video.mp4"
        create_clip(path, color)
        paths.append(path)
    return project, paths


def test_movie_merge_produces_valid_mp4(clips):
    project, paths = clips
    output = merge_clips(paths, project / "movie_complete.mp4")
    metadata = probe(output)
    assert any(s.get("codec_type") == "video" for s in metadata["streams"])
    assert any(s.get("codec_type") == "audio" for s in metadata["streams"])
    assert 2.7 <= float(metadata["format"]["duration"]) <= 3.5


def test_movie_merge_preserves_scene_order(clips):
    project, paths = clips
    output = merge_clips(paths, project / "ordered.mp4")
    for timestamp, dominant in ((0.5, 0), (1.5, 1), (2.5, 2)):
        rgb = sample_rgb(output, timestamp)
        assert rgb[dominant] == max(rgb), (timestamp, rgb)
        assert rgb[dominant] > 50, (timestamp, rgb)


def test_movie_merge_rejects_missing_mp4(clips):
    project, paths = clips
    paths[1].unlink()
    with pytest.raises(FileNotFoundError, match="Missing scene MP4"):
        merge_clips(paths, project / "should_not_exist.mp4")
    assert not (project / "should_not_exist.mp4").exists()


def test_movie_merge_isolated_between_projects(clips, tmp_path):
    project, paths = clips
    other = tmp_path / "project_B"
    second = other / "scenes" / "scene_001" / "video.mp4"
    create_clip(second, "yellow")
    first_output = merge_clips(paths, project / "movie_complete.mp4")
    second_output = merge_clips([second], other / "movie_complete.mp4")
    assert first_output != second_output
    assert float(probe(first_output)["format"]["duration"]) > 2.7
    assert 0.8 <= float(probe(second_output)["format"]["duration"]) <= 1.3


def test_movie_merge_uses_explicit_selected_version(clips):
    project, paths = clips
    alternate = paths[1].with_name("video_approved.mp4")
    create_clip(alternate, "yellow")
    selected_paths = [paths[0], alternate, paths[2]]
    output = merge_clips(selected_paths, project / "approved_version_movie.mp4")
    rgb = sample_rgb(output, 1.5)
    # Yellow has strong red and green; original green has low red.
    assert rgb[0] > 100 and rgb[1] > 100 and rgb[2] < 100, rgb
