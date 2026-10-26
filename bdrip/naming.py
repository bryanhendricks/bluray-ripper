"""Plex/Jellyfin-friendly output paths."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .errors import ConfigError

_NAME_YEAR_RE = re.compile(r"^\s*(?P<title>.*?)\s*\((?P<year>\d{4})\)\s*$")
# Characters that are invalid on common filesystems/SMB shares a library may live on.
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_DISC_NUMBER = re.compile(r"[\s:,-]*\b(?:dis[ck]|D)\s*\d+\s*$", re.I)  # "Iron Man Disc 1" -> "Iron Man"
_VOLUME_NOISE = re.compile(r"\b(BLU[- ]?RAY|BLURAY|BD|BD50|BD25|DISC\s*\d+|D\d|WS|FS|US|UK|EU|NA)\b", re.I)


@dataclass
class MediaName:
    title: str
    year: int | None = None

    @property
    def name(self) -> str:
        return f"{self.title} ({self.year})" if self.year else self.title


def parse_name(text: str) -> MediaName:
    """'Movie (2010)' -> MediaName('Movie', 2010); 'Movie' -> MediaName('Movie')."""
    m = _NAME_YEAR_RE.match(text)
    if m and m.group("title"):
        return MediaName(m.group("title"), int(m.group("year")))
    title = text.strip()
    if not title:
        raise ValueError("empty name")
    return MediaName(title)


def suggest_name(disc_name: str, volume_id: str) -> MediaName:
    """Best-effort name from disc metadata, e.g. 'EXAMPLE_MOVIE_2010' -> 'Example Movie (2010)'."""
    if disc_name and not disc_name.isupper():
        return parse_name(_DISC_NUMBER.sub("", disc_name).strip() or disc_name)
    raw = disc_name or volume_id or "Unknown Disc"
    text = re.sub(r"[_.]+", " ", raw)
    year = None
    m = re.search(r"\b(19[2-9]\d|20\d\d)\b", text)
    if m:
        year = int(m.group(1))
        text = text[: m.start()] + text[m.end():]
    text = _VOLUME_NOISE.sub(" ", text)
    text = " ".join(text.split()) or "Unknown Disc"
    if text.isupper() or text.islower():
        text = text.title()
    return MediaName(text, year)


def sanitize(component: str) -> str:
    cleaned = _BAD_CHARS.sub(lambda m: " - " if m.group() == ":" else "", component)
    cleaned = " ".join(cleaned.split()).strip(" .")
    return cleaned or "Untitled"


def render(template: str, output_dir: Path, **values) -> Path:
    """Render a path template (without extension) below ``output_dir``.

    String values are sanitised before substitution, so '/' in a template is
    the only thing that creates directories.
    """
    safe = {k: sanitize(v) if isinstance(v, str) else v for k, v in values.items()}
    try:
        rel = template.format(**safe)
    except (KeyError, ValueError, IndexError) as exc:
        raise ConfigError(f"bad naming template {template!r}: {exc}",
                          "Available fields: name, title, year, number, season, episode.") from exc
    parts = [p.strip() for p in rel.replace("\\", "/").split("/") if p.strip()]
    if not parts or any(p in (".", "..") for p in parts):
        raise ConfigError(f"naming template {template!r} produced an invalid path: {rel!r}")
    # Append rather than with_suffix(): titles like "Mr. Smith" contain dots.
    return output_dir.joinpath(*parts[:-1], parts[-1] + ".mkv")


def movie_path(output_dir: Path, media: MediaName, template: str) -> Path:
    return render(template, output_dir, name=media.name, title=media.title, year=media.year or "", number=1)


def multi_path(output_dir: Path, media: MediaName, template: str, number: int) -> Path:
    return render(template, output_dir, name=media.name, title=media.title, year=media.year or "", number=number)


def tv_path(output_dir: Path, media: MediaName, template: str, season: int, episode: int) -> Path:
    return render(template, output_dir, name=media.name, title=media.title, year=media.year or "",
                  season=season, episode=episode, number=episode)
