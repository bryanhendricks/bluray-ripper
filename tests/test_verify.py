"""verify_output on small real files; needs ffmpeg."""

import shutil
import subprocess

import pytest

from bdrip.models import Title
from bdrip.verify import verify_output

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")


def make(path, video, *audio):
    cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=d={video}:s=64x36:r=24"]
    for length in audio:
        cmd += ["-f", "lavfi", "-i", f"sine=d={length}"]
    for i in range(len(audio) + 1):
        cmd += ["-map", str(i)]
    subprocess.run([*cmd, "-c:v", "mpeg4", "-c:a", "ac3", str(path)], check=True)
    return path


def check(path, seconds):
    return verify_output(path, Title(1, "0", seconds), expect_audio=2)


def test_overrunning_audio_track_is_only_a_warning(tmp_path):
    vr = check(make(tmp_path / "a.mkv", 90, 90, 110), 90)
    assert vr.ok and vr.duration == pytest.approx(90, abs=1)
    assert "stream #2" in vr.warnings[0] and "stream #1" not in vr.warnings[0]


def test_video_that_is_too_long_still_fails(tmp_path):
    vr = check(make(tmp_path / "a.mkv", 110, 110, 110), 90)
    assert not vr.ok and "longer" in vr.problems[0]


def test_short_video_with_overrunning_audio_still_fails(tmp_path):
    assert not check(make(tmp_path / "a.mkv", 60, 60, 110), 90).ok


def test_short_file_still_fails(tmp_path):
    vr = check(make(tmp_path / "a.mkv", 60, 60, 60), 90)
    assert not vr.ok and "shorter" in vr.problems[0]
