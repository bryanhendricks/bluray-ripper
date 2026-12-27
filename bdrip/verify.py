"""ffprobe-based output verification."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import ffmpeg, proc
from .models import Title
from .units import format_hms


@dataclass
class VerifyResult:
    ok: bool
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    duration: float | None = None
    skipped: bool = False  # ffprobe unavailable


def verify_output(path: Path, title: Title, tolerance_seconds: float = 5.0, tolerance_percent: float = 1.0,
                  expect_audio: int | None = None, expect_subtitles: int | None = None) -> VerifyResult:
    if proc.which("ffprobe") is None:
        return VerifyResult(True, warnings=["ffprobe not installed; output not verified"], skipped=True)
    problems: list[str] = []
    warnings: list[str] = []
    if not path.exists() or path.stat().st_size == 0:
        return VerifyResult(False, [f"{path.name} is missing or empty"])
    try:
        data = ffmpeg.ffprobe(["-i", str(path)])
    except Exception as exc:  # unreadable output is a verification failure, not a crash
        return VerifyResult(False, [f"ffprobe could not read the output: {exc}"])

    duration = ffmpeg.duration_from_ffprobe(data)
    if duration is None:
        problems.append("output has no duration (truncated or corrupt file?)")
    elif title.duration:
        allowed = max(tolerance_seconds, title.duration * tolerance_percent / 100)
        if duration - title.duration > allowed:
            # The file is as long as its longest track, and discs exist where one
            # audio track overruns by minutes. What counts is the video.
            ends = ffmpeg.track_ends(path, title.duration - 60)
            video_end = max((end for kind, end in ends.values() if kind == "video"), default=None)
            if video_end is not None and abs(video_end - title.duration) <= allowed:
                late = [f"{kind} track (stream #{i}) runs until {format_hms(end)}"
                        for i, (kind, end) in sorted(ends.items()) if end - title.duration > allowed]
                warnings.append(f"the video is the right length ({format_hms(video_end)}), but "
                                + (", ".join(late) or f"the file says it is {format_hms(duration)}")
                                + "; players may show the longer time")
                duration = video_end
        diff = duration - title.duration
        if abs(diff) > allowed:
            kind = "shorter" if diff < 0 else "longer"
            problems.append(f"output is {format_hms(duration)} but the title is {format_hms(title.duration)} "
                            f"({abs(diff):.0f}s {kind}; allowed {allowed:.0f}s)")

    streams = ffmpeg.streams_from_ffprobe(data)
    counts = {k: sum(1 for s in streams if s.kind == k) for k in ("video", "audio", "subtitle")}
    if counts["video"] == 0:
        problems.append("output has no video stream")
    if expect_audio and counts["audio"] == 0:
        problems.append("output has no audio track")
    # Fewer tracks than listed is only a warning: backends may legitimately drop
    # some (MakeMKV's default selection rule skips e.g. lossy cores).
    if expect_audio is not None and 0 < counts["audio"] < expect_audio:
        warnings.append(f"output has {counts['audio']} audio track(s), the disc lists {expect_audio}")
    if expect_subtitles is not None and counts["subtitle"] < expect_subtitles:
        warnings.append(f"output has {counts['subtitle']} subtitle track(s), the disc lists {expect_subtitles}")
    return VerifyResult(not problems, problems, warnings, duration)
