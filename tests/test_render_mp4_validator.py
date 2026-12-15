"""C3.3 tests use temporary MP4 and real FFmpeg/FFprobe, never project data."""
import shutil
import subprocess
import pytest
from orchestration.render_mp4_validator import validate_mp4

@pytest.fixture
def media(tmp_path):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('FFmpeg and FFprobe required')
    p = tmp_path / 'sample.mp4'
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','lavfi',
        '-i','color=c=blue:s=160x120:r=10:d=1','-c:v','mpeg4','-q:v','3',str(p)],
        check=True,timeout=30)
    return p

def test_valid_video(media):
    result=validate_mp4(media)
    assert result.valid and result.width==160 and result.height==120

def test_audio_requirement(media):
    result=validate_mp4(media,require_audio=True)
    assert not result.valid and 'Missing required audio' in result.errors

def test_min_duration(media):
    assert not validate_mp4(media,min_duration=2).valid

def test_min_resolution(media):
    assert not validate_mp4(media,min_width=1920).valid

def test_missing_file(tmp_path):
    assert not validate_mp4(tmp_path/'missing.mp4').valid

def test_corrupt_file(tmp_path):
    p=tmp_path/'bad.mp4';p.write_bytes(b'not a video')
    assert not validate_mp4(p).valid

def test_empty_file(tmp_path):
    p=tmp_path/'empty.mp4';p.touch()
    assert not validate_mp4(p).valid

def test_wrong_extension(tmp_path):
    p=tmp_path/'video.txt';p.write_bytes(b'anything')
    assert not validate_mp4(p).valid
