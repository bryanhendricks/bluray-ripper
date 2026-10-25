"""--audio-langs / --sub-langs: drop unwanted tracks with a stream-copy remux."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import ffmpeg, proc
from .backends.base import ProgressCallback, no_progress
from .errors import BdripError

# ISO 639-1 and both ISO 639-2 forms (bibliographic/terminology) of common languages.
_LANG_GROUPS = [
    {"en", "eng"}, {"de", "ger", "deu"}, {"fr", "fre", "fra"}, {"es", "spa"}, {"it", "ita"},
    {"ja", "jpn"}, {"zh", "chi", "zho"}, {"ko", "kor"}, {"nl", "dut", "nld"}, {"pt", "por"},
    {"ru", "rus"}, {"sv", "swe"}, {"da", "dan"}, {"no", "nor", "nob", "nno"}, {"fi", "fin"},
    {"pl", "pol"}, {"cs", "cze", "ces"}, {"hu", "hun"}, {"tr", "tur"}, {"el", "gre", "ell"},
    {"he", "heb"}, {"ar", "ara"}, {"hi", "hin"}, {"th", "tha"}, {"is", "ice", "isl"},
]


def lang_set(codes: list[str]) -> set[str]:
    out = set()
    for code in codes:
        c = code.strip().lower()
        if not c:
            continue
        out.add(c)
        for group in _LANG_GROUPS:
            if c in group:
                out |= group
    return out


def parse_langs(text: str | None) -> list[str] | None:
    if text is None:
        return None
    langs = [p.strip().lower() for p in text.split(",") if p.strip()]
    return langs or None


@dataclass
class TrackPlan:
    keep: list[int]  # absolute ffprobe stream indexes
    dropped: int = 0
    warnings: list[str] = field(default_factory=list)


def plan(data: dict, audio_langs: list[str] | None, sub_langs: list[str] | None) -> TrackPlan:
    """Which streams to keep. Tracks with unknown language are kept; if a filter
    would remove every audio track, all audio is kept instead."""
    want = {"audio": lang_set(audio_langs) if audio_langs else None,
            "subtitle": lang_set(sub_langs) if sub_langs else None}
    keep: dict[str, list[int]] = {"video": [], "audio": [], "subtitle": [], "other": []}
    all_audio: list[int] = []
    warnings = []
    unknown = {"audio": 0, "subtitle": 0}
    for s in data.get("streams", []):
        kind = s.get("codec_type", "")
        idx = s["index"]
        if kind == "audio":
            all_audio.append(idx)
        if kind not in want or want[kind] is None:
            keep["video" if kind == "video" else "other" if kind not in want else kind].append(idx)
            continue
        lang = ((s.get("tags") or {}).get("language") or "").lower()
        if not lang or lang == "und":
            unknown[kind] += 1
            keep[kind].append(idx)
        elif lang in want[kind]:
            keep[kind].append(idx)
    for kind, n in unknown.items():
        if n:
            warnings.append(f"kept {n} {kind} track(s) with no language tag")
    if want["audio"] is not None and not keep["audio"] and all_audio:
        warnings.append("no audio track matched --audio-langs; keeping all audio")
        keep["audio"] = all_audio
    # attachments/data ("other") are dropped; mkv from a Blu-ray has none worth keeping
    kept = sorted(keep["video"] + keep["audio"] + keep["subtitle"])
    total = sum(1 for s in data.get("streams", []) if s.get("codec_type") in ("video", "audio", "subtitle"))
    return TrackPlan(kept, total - len(kept), warnings)


def filter_tracks(src: Path, dst: Path, audio_langs: list[str] | None, sub_langs: list[str] | None,
                  progress: ProgressCallback = no_progress) -> TrackPlan | None:
    """Remux ``src`` to ``dst`` keeping only wanted tracks. Returns None (and
    writes nothing) when no track would be dropped."""
    if not audio_langs and not sub_langs:
        return None
    if proc.which("ffmpeg") is None or proc.which("ffprobe") is None:
        raise BdripError("--audio-langs/--sub-langs need ffmpeg and ffprobe.", "Install ffmpeg (bdrip doctor).")
    data = ffmpeg.ffprobe(["-i", str(src)])
    tp = plan(data, audio_langs, sub_langs)
    if tp.dropped == 0:
        return tp
    duration = ffmpeg.duration_from_ffprobe(data) or 0
    cmd = [*ffmpeg.FFMPEG_BASE, "-i", str(src)]
    for idx in tp.keep:
        cmd += ["-map", f"0:{idx}"]
    cmd += ["-map_chapters", "0", "-c", "copy", "-f", "matroska", str(dst)]
    parser = ffmpeg.ProgressParser()

    def on_line(line: str) -> None:
        pos = parser.feed(line)
        if pos is not None and duration:
            progress(min(pos / duration, 1.0), "filtering tracks")

    res = proc.stream(cmd, on_line)
    if res.returncode != 0:
        raise BdripError("ffmpeg failed while filtering tracks:\n" + "\n".join(res.stderr.splitlines()[-8:]))
    return tp
