"""Parsing and formatting of durations and sizes."""

from __future__ import annotations

import re

_LENGTH_RE = re.compile(r"^\s*(?:(\d+(?:\.\d+)?)\s*h)?\s*(?:(\d+(?:\.\d+)?)\s*m)?\s*(?:(\d+(?:\.\d+)?)\s*s)?\s*$", re.I)


def parse_hms(text: str) -> float:
    """'2:10:27' / '02:10:27.5' / '10:27' -> seconds."""
    parts = text.strip().split(":")
    if not 1 <= len(parts) <= 3:
        raise ValueError(f"not a duration: {text!r}")
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + float(part)
    return seconds


def parse_length(text: str | int | float) -> float:
    """User-facing length: '20m', '1h30m', '90s', '1:30:00' or plain seconds."""
    if isinstance(text, (int, float)):
        return float(text)
    s = text.strip()
    if not s:
        raise ValueError("empty length")
    if ":" in s:
        return parse_hms(s)
    try:
        return float(s)
    except ValueError:
        pass
    m = _LENGTH_RE.match(s)
    if not m or not any(m.groups()):
        raise ValueError(f"not a length: {text!r} (use e.g. 20m, 1h30m, 90s)")
    h, mi, se = (float(g) if g else 0.0 for g in m.groups())
    return h * 3600 + mi * 60 + se


def format_hms(seconds: float | None) -> str:
    if seconds is None:
        return "?"
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"


def format_size(num_bytes: int | float | None) -> str:
    if num_bytes is None:
        return "?"
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(value) < 1000 or unit == "TB":
            return f"{value:.0f} {unit}" if unit in ("B", "KB") else f"{value:.1f} {unit}"
        value /= 1000
    raise AssertionError("unreachable")


def estimate_size(duration: float, mbps: float) -> int:
    """Estimate a remux size from duration and an assumed average bitrate."""
    return int(duration * mbps * 1_000_000 / 8)
