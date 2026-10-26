"""Backend-neutral description of a disc and its titles."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Stream:
    kind: str  # "video" | "audio" | "subtitle"
    codec: str = ""
    language: str = ""  # ISO 639-2 code if known, else ""
    description: str = ""
    channels: int | None = None
    resolution: str = ""
    # Made by the backend from another track (MakeMKV's "forced only" subtitles);
    # not counted as a separate track of the disc.
    derived: bool = False

    def summary(self) -> str:
        bits = [self.language or "und", self.description or self.codec]
        if self.kind == "video" and self.resolution:
            bits = [self.codec or self.description, self.resolution]
        return " ".join(b for b in bits if b)


@dataclass
class Title:
    number: int  # 1-based number shown by `bdrip scan`, used by --titles
    id: str  # backend-specific: mpls number for libbluray, title index for MakeMKV
    duration: float  # seconds
    playlist: str | None = None  # "00800.mpls"
    chapters: int = 0
    angles: int = 1
    size_bytes: int | None = None
    size_is_estimate: bool = True
    clips: tuple[str, ...] = ()  # ordered clip ids (m2ts numbers) for duplicate detection, if known
    clip_count: int | None = None  # number of clips, when the ids themselves are unknown
    streams: list[Stream] = field(default_factory=list)
    # Counts reported by the enumerator when full stream info was not probed.
    video_count: int | None = None
    audio_count: int | None = None
    subtitle_count: int | None = None

    def count(self, kind: str) -> int | None:
        explicit = {"video": self.video_count, "audio": self.audio_count, "subtitle": self.subtitle_count}[kind]
        if explicit is not None:
            return explicit
        if self.streams:
            return sum(1 for s in self.streams if s.kind == kind and not s.derived)
        return None

    @property
    def n_clips(self) -> int | None:
        return len(self.clips) if self.clips else self.clip_count

    def streams_of(self, kind: str) -> list[Stream]:
        return [s for s in self.streams if s.kind == kind]


@dataclass
class Disc:
    device: str
    backend: str
    volume_id: str = ""
    name: str = ""  # human-friendly name when the disc provides one
    titles: list[Title] = field(default_factory=list)
    encrypted: bool | None = None
    main_title_hint: int | None = None  # title number the enumerator itself considers the main title
    notes: list[str] = field(default_factory=list)

    @property
    def display_name(self) -> str:
        return self.name or self.volume_id or "Unknown disc"

    def title_by_number(self, number: int) -> Title | None:
        return next((t for t in self.titles if t.number == number), None)

    def title_by_playlist(self, playlist: str) -> Title | None:
        want = normalize_playlist(playlist)
        return next((t for t in self.titles if t.playlist and normalize_playlist(t.playlist) == want), None)


def normalize_playlist(value: str) -> str:
    """'800', '00800', '00800.mpls' -> '00800.mpls'."""
    stem = value.strip().lower().removesuffix(".mpls")
    return f"{int(stem):05d}.mpls"
