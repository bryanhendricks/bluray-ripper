"""Optional post-processing: re-encode a remux with HandBrakeCLI or ffmpeg.

Default profile: x265 10-bit, RF/CRF 21, preset slow, every audio track passed
through plus an AAC stereo compatibility track, subtitles passed through, MKV.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import ffmpeg, proc
from .backends.base import ProgressCallback, no_progress
from .config import CompressConfig
from .errors import BackendUnavailableError, BdripError

# HandBrake encoder name -> (ffmpeg encoder, pix_fmt)
FFMPEG_VIDEO = {
    "x265_10bit": ("libx265", "yuv420p10le"),
    "x265": ("libx265", "yuv420p"),
    "x264": ("libx264", "yuv420p"),
    "x264_10bit": ("libx264", "yuv420p10le"),
}
_HB_PROGRESS_RE = re.compile(r"Encoding: task (\d+) of (\d+), ([\d.]+) %(?:.*ETA ([\dhms]+))?")


def choose_encoder(cfg: CompressConfig) -> str:
    if cfg.encoder == "handbrake" or (cfg.encoder == "auto" and proc.which("HandBrakeCLI")):
        if not proc.which("HandBrakeCLI"):
            raise BackendUnavailableError("HandBrakeCLI is not installed.",
                                          "Install handbrake-cli / HandBrake-cli, or set compress.encoder = \"ffmpeg\".")
        return "handbrake"
    if not proc.which("ffmpeg"):
        raise BackendUnavailableError("--compress needs HandBrakeCLI or ffmpeg.", "Run 'bdrip doctor'.")
    return "ffmpeg"


def output_path(src: Path, cfg: CompressConfig) -> Path:
    return src.with_name(src.stem + cfg.suffix + ".mkv")


def handbrake_command(src: Path, dst: Path, audio_count: int, cfg: CompressConfig) -> list[str]:
    cmd = ["HandBrakeCLI", "-i", str(src), "-o", str(dst), "-f", "av_mkv", "-m",
           "-e", cfg.video_codec, "-q", f"{cfg.quality:g}", "--encoder-preset", cfg.preset]
    if audio_count:
        tracks = [str(i) for i in range(1, audio_count + 1)]
        encoders = ["copy"] * audio_count
        mixdowns = ["none"] * audio_count
        if cfg.aac_stereo:
            tracks.append("1")
            encoders.append("av_aac")
            mixdowns.append("stereo")
        cmd += ["-a", ",".join(tracks), "-E", ",".join(encoders), "-6", ",".join(mixdowns),
                "-B", ",".join([str(cfg.aac_bitrate)] * len(tracks)), "--audio-fallback", "av_aac"]
    cmd += ["--all-subtitles", "--subtitle-burned=none", *cfg.extra_args]
    return cmd


def ffmpeg_command(src: Path, dst: Path, audio_count: int, cfg: CompressConfig) -> list[str]:
    try:
        vcodec, pix_fmt = FFMPEG_VIDEO[cfg.video_codec]
    except KeyError:
        raise BdripError(f"compress.video_codec {cfg.video_codec!r} has no ffmpeg mapping",
                         f"Use one of {', '.join(FFMPEG_VIDEO)} or set compress.encoder = \"handbrake\".") from None
    cmd = [*ffmpeg.FFMPEG_BASE, "-i", str(src), "-map", "0:v:0", "-map", "0:a?"]
    if cfg.aac_stereo and audio_count:
        cmd += ["-map", "0:a:0"]
    cmd += ["-map", "0:s?", "-map_chapters", "0", "-c", "copy",
            "-c:v:0", vcodec, "-pix_fmt", pix_fmt, "-crf", f"{cfg.quality:g}", "-preset", cfg.preset]
    if vcodec == "libx265":
        cmd += ["-x265-params", "log-level=error"]
    if cfg.aac_stereo and audio_count:
        n = audio_count  # the extra track is the last audio stream
        cmd += [f"-c:a:{n}", "aac", f"-ac:a:{n}", "2", f"-b:a:{n}", f"{cfg.aac_bitrate}k",
                f"-metadata:s:a:{n}", "title=Stereo (AAC)", f"-disposition:a:{n}", "0"]
    cmd += [*cfg.extra_args, "-f", "matroska", str(dst)]
    return cmd


def compress(src: Path, cfg: CompressConfig, progress: ProgressCallback = no_progress,
             dst: Path | None = None) -> Path:
    """Encode ``src``; returns the new file. Partial output is removed on failure or Ctrl-C."""
    encoder = choose_encoder(cfg)
    dst = dst or output_path(src, cfg)
    partial = dst.with_name(dst.name + ".partial")
    data = ffmpeg.ffprobe(["-i", str(src)]) if proc.which("ffprobe") else {}
    audio_count = sum(1 for s in data.get("streams", []) if s.get("codec_type") == "audio")
    duration = ffmpeg.duration_from_ffprobe(data) or 0

    if encoder == "handbrake":
        cmd = handbrake_command(src, partial, audio_count, cfg)

        def on_line(line: str) -> None:
            m = _HB_PROGRESS_RE.search(line)
            if m:
                task, tasks, pct = int(m.group(1)), int(m.group(2)), float(m.group(3))
                progress(((task - 1) + pct / 100) / tasks, "HandBrake")
    else:
        cmd = ffmpeg_command(src, partial, audio_count, cfg)
        parser = ffmpeg.ProgressParser()

        def on_line(line: str) -> None:
            pos = parser.feed(line)
            if pos is not None and duration:
                progress(min(pos / duration, 1.0), parser.speed)

    try:
        res = proc.stream(cmd, on_line)
        if res.returncode != 0 or not partial.exists() or partial.stat().st_size == 0:
            tail = "\n".join((res.stderr or res.stdout).splitlines()[-10:])
            raise BdripError(f"{cmd[0]} failed to compress {src.name}." + (f"\n{tail}" if tail else ""))
        partial.replace(dst)
    finally:
        partial.unlink(missing_ok=True)
    return dst
