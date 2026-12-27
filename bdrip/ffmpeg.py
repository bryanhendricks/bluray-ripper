"""Shared ffmpeg/ffprobe helpers: probing and ``-progress`` parsing."""

from __future__ import annotations

import json
from pathlib import Path

from . import proc
from .errors import ToolFailedError
from .models import Stream

# Big enough to see every stream of a Blu-ray m2ts, which may start late.
PROBE_INPUT_ARGS = ["-analyzeduration", "100M", "-probesize", "100M"]

_KIND = {"video": "video", "audio": "audio", "subtitle": "subtitle"}


def ffprobe(input_args: list[str], timeout: float = 120) -> dict:
    """Run ffprobe on ``input_args`` (e.g. ``["-i", "file.mkv"]``) and return its JSON."""
    res = proc.run(
        ["ffprobe", "-v", "error", *PROBE_INPUT_ARGS, *input_args,
         "-show_format", "-show_streams", "-show_chapters", "-of", "json"],
        timeout=timeout,
        check=False,
    )
    if res.returncode != 0:
        raise ToolFailedError(res, "ffprobe failed")
    try:
        return json.loads(res.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise ToolFailedError(res, f"ffprobe returned invalid JSON: {exc}") from exc


def streams_from_ffprobe(data: dict) -> list[Stream]:
    out = []
    for s in data.get("streams", []):
        kind = _KIND.get(s.get("codec_type", ""))
        if not kind:
            continue
        tags = {k.lower(): v for k, v in (s.get("tags") or {}).items()}
        lang = tags.get("language", "")
        if lang == "und":
            lang = ""
        desc = s.get("profile") or s.get("codec_long_name") or ""
        if kind == "audio" and s.get("channel_layout"):
            desc = f"{desc} {s['channel_layout']}".strip()
        if tags.get("title"):
            desc = tags["title"]
        res = f"{s['width']}x{s['height']}" if s.get("width") and s.get("height") else ""
        out.append(Stream(kind=kind, codec=s.get("codec_name", ""), language=lang,
                          description=desc, channels=s.get("channels"), resolution=res))
    return out


def duration_from_ffprobe(data: dict) -> float | None:
    try:
        return float(data.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        return None


def track_ends(path: Path, start: float, timeout: float = 900) -> dict[int, tuple[str, float]]:
    """Where each track really ends: stream index -> (kind, seconds).

    Reads only the packets after ``start`` seconds, so tracks that end before
    that are left out.
    """
    res = proc.run(
        ["ffprobe", "-v", "error", "-read_intervals", f"{max(start, 0):.0f}", "-i", str(path),
         "-show_entries", "packet=codec_type,stream_index,pts_time", "-of", "csv=p=0"],
        timeout=timeout,
        check=False,
    )
    ends: dict[int, tuple[str, float]] = {}
    for line in res.stdout.splitlines():
        try:
            kind, index, pts = line.strip().split(",")[:3]
            if float(pts) > ends.get(int(index), ("", 0.0))[1]:
                ends[int(index)] = (kind, float(pts))
        except ValueError:  # e.g. pts "N/A"
            continue
    return ends


class ProgressParser:
    """Parses ``ffmpeg -progress pipe:1`` key=value output.

    ``feed`` returns the encoded position in seconds whenever a progress block
    completes, else None.
    """

    def __init__(self) -> None:
        self.position: float = 0.0
        self.total_size: int | None = None
        self.speed: str = ""
        self.ended = False

    def feed(self, line: str) -> float | None:
        key, sep, value = line.strip().partition("=")
        if not sep:
            return None
        if key in ("out_time_us", "out_time_ms"):  # both are microseconds in practice
            try:
                self.position = max(0.0, int(value) / 1_000_000)
            except ValueError:
                pass
        elif key == "total_size":
            try:
                self.total_size = int(value)
            except ValueError:
                pass
        elif key == "speed":
            self.speed = value.strip()
        elif key == "progress":
            self.ended = value.strip() == "end"
            return self.position
        return None


FFMPEG_BASE = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "warning", "-nostats", "-progress", "pipe:1"]
