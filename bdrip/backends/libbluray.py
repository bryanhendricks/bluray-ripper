"""Backend A: libbluray (bd_info / bd_list_titles) for enumeration, ffmpeg's
``bluray:`` protocol for ripping. Decryption, if any, is entirely libaacs /
libbdplus's business; this module only reads their status.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import ffmpeg, proc
from ..errors import BdripError, DecryptionError, NoDiscError, ReadError, ToolFailedError, ToolNotFoundError
from ..models import Disc, Stream, Title, normalize_playlist
from ..units import estimate_size, format_hms, parse_hms
from .base import Backend, ProgressCallback, no_progress

MAKEMKV_SUGGESTION = "Try the MakeMKV backend instead: bdrip rip --backend makemkv"

# libaacs error codes (aacs.h)
AACS_ERRORS = {
    -1: "the disc's AACS data looks corrupted (dirty or damaged disc?)",
    -2: "libaacs found no configuration file (KEYDB.cfg)",
    -3: "libaacs has no processing key that works for this disc",
    -4: "libaacs has no usable host certificate",
    -5: "libaacs' host certificate has been revoked by this disc",
    -6: "libaacs could not open the drive for authentication (MMC open failed)",
    -7: "drive authentication failed (MMC failure)",
    -8: "libaacs has no disc key / VUK for this disc",
}


@dataclass
class BdInfo:
    volume_id: str = ""
    disc_name: str = ""
    bluray_detected: bool | None = None
    aacs_detected: bool | None = None
    libaacs_detected: bool | None = None
    aacs_handled: bool | None = None
    aacs_error_code: int | None = None
    aacs_reason: str = ""  # e.g. "AACS configuration file missing"
    bdplus_detected: bool | None = None
    libbdplus_detected: bool | None = None
    bdplus_handled: bool | None = None
    raw: dict[str, str] = field(default_factory=dict)


_REASON_RE = re.compile(r"^\s+\((.+)\)\s*$")
_AACS_OPEN_RE = re.compile(r"aacs_open\(\) failed:\s*(-?\d+)")
_KV_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9+ /_-]*?)\s*:\s*(.*?)\s*$")


def _yes(value: str | None) -> bool | None:
    if value is None:
        return None
    v = value.strip().lower()
    if v in ("yes", "true", "1"):
        return True
    if v in ("no", "false", "0"):
        return False
    return None


def parse_bd_info(text: str) -> BdInfo:
    raw: dict[str, str] = {}
    reasons: dict[str, str] = {}
    last_key = ""
    for line in text.splitlines():
        m = _KV_RE.match(line)
        if m and m.group(2):
            last_key = " ".join(m.group(1).lower().split())
            raw.setdefault(last_key, m.group(2))
            continue
        # bd_info explains a "no" on the following indented line: "      (AACS configuration file missing)"
        r = _REASON_RE.match(line)
        if r and last_key:
            reasons.setdefault(last_key, r.group(1))
    info = BdInfo(raw=raw)
    info.volume_id = raw.get("volume identifier", "")
    info.disc_name = raw.get("disc name", "") or raw.get("di_name", "") or raw.get("name", "")
    info.bluray_detected = _yes(raw.get("bluray detected"))
    info.aacs_detected = _yes(raw.get("aacs detected"))
    info.libaacs_detected = _yes(raw.get("libaacs detected"))
    info.aacs_handled = _yes(raw.get("aacs handled"))
    code = raw.get("aacs error code")
    if code and re.fullmatch(r"-?\d+", code.strip()):
        info.aacs_error_code = int(code)
    elif (m := _AACS_OPEN_RE.search(text)):  # libbluray's log on stderr: "aacs_open() failed: -2!"
        info.aacs_error_code = int(m.group(1))
    info.aacs_reason = reasons.get("aacs handled", "")
    info.bdplus_detected = _yes(raw.get("bd+ detected"))
    info.libbdplus_detected = _yes(raw.get("libbdplus detected"))
    info.bdplus_handled = _yes(raw.get("bd+ handled"))
    return info


def decryption_problem(info: BdInfo) -> DecryptionError | None:
    """Turn bd_info's AACS/BD+ status into an error, or None if the disc is readable."""
    if info.aacs_detected:
        if info.libaacs_detected is False:
            return DecryptionError(
                "This disc uses AACS and libaacs is not installed, so the libbluray backend cannot read it.",
                "Install libaacs (Debian/Ubuntu: libaacs0, Fedora: libaacs), or " + MAKEMKV_SUGGESTION,
            )
        if info.aacs_handled is False:
            reason = AACS_ERRORS.get(info.aacs_error_code or 0) or info.aacs_reason or "libaacs could not decrypt it"
            return DecryptionError(
                f"This disc isn't readable with the open-source stack: {reason}.",
                MAKEMKV_SUGGESTION,
            )
    if info.bdplus_detected:
        if info.libbdplus_detected is False:
            return DecryptionError(
                "This disc uses BD+ and libbdplus is not installed, so the libbluray backend cannot read it.",
                "Install libbdplus (Debian/Ubuntu: libbdplus0), or " + MAKEMKV_SUGGESTION,
            )
        if info.bdplus_handled is False:
            return DecryptionError("This disc's BD+ protection isn't handled by the open-source stack.",
                                   MAKEMKV_SUGGESTION)
    return None


_INDEX_RE = re.compile(r"^\s*index\s*:\s*(\d+)", re.I)
_FIELDS = {
    "duration": re.compile(r"duration\s*:\s*(\d+:\d{2}:\d{2}(?:\.\d+)?)", re.I),
    "chapters": re.compile(r"chapters\s*:\s*(\d+)", re.I),
    "angles": re.compile(r"angles\s*:\s*(\d+)", re.I),
    "playlist": re.compile(r"playlist\s*:\s*(\d{1,5})(?:\.mpls)?", re.I),
    "video": re.compile(r"(?<![A-Z])V\s*:\s*(\d+)"),
    "audio": re.compile(r"(?<![A-Z])A\s*:\s*(\d+)"),
    "pg": re.compile(r"\bPG\s*:\s*(\d+)"),
}
_CLIP_COUNT_RE = re.compile(r"clips\s*:\s*(\d+)", re.I)
_CLIP_RE = re.compile(r"(\d{5})\.m2ts|clip[ _]?id\s*:\s*(\d{5})", re.I)
# `-l` adds indented language lines: "AUD: eng fra spa" / "PG : eng eng fra"
_LANG_LINE_RE = re.compile(r"^\s+(AUD|PG)\s*:\s*(.*)$")
_MAIN_TITLE_RE = re.compile(r"^\s*Main title\s*:\s*(\d+)", re.I | re.M)


def parse_main_title(text: str) -> int | None:
    """bd_list_titles' own main-title guess ("Main title: 11"), as a title number."""
    m = _MAIN_TITLE_RE.search(text)
    return int(m.group(1)) if m else None


def parse_bd_list_titles(text: str, size_mbps: float = 40.0) -> list[Title]:
    """Parse ``bd_list_titles -l -s 0`` output (libbluray 1.4).

    Tolerant by design: fields are matched individually. Indented ``AUD:`` /
    ``PG :`` lines give track languages. libbluray 1.4 prints no clip ids, but
    any indented line naming one (``00055.m2ts``, as some builds print) is
    collected for duplicate detection.
    """
    titles: list[Title] = []
    current: Title | None = None
    clips: list[str] = []

    def finish() -> None:
        if current is not None:
            current.clips = tuple(clips)
            titles.append(current)

    for line in text.splitlines():
        m = _INDEX_RE.match(line)
        if m:
            finish()
            clips = []
            vals = {k: (r.search(line).group(1) if r.search(line) else None) for k, r in _FIELDS.items()}
            if vals["duration"] is None or vals["playlist"] is None:
                current = None
                continue
            duration = parse_hms(vals["duration"])
            current = Title(
                number=int(m.group(1)),
                id=str(int(vals["playlist"])),
                playlist=normalize_playlist(vals["playlist"]),
                duration=duration,
                chapters=int(vals["chapters"] or 0),
                angles=int(vals["angles"] or 1),
                size_bytes=estimate_size(duration, size_mbps),
                size_is_estimate=True,
                video_count=int(vals["video"]) if vals["video"] else None,
                audio_count=int(vals["audio"]) if vals["audio"] else None,
                subtitle_count=int(vals["pg"]) if vals["pg"] else None,
                clip_count=int(cc.group(1)) if (cc := _CLIP_COUNT_RE.search(line)) else None,
            )
        elif current is not None and line[:1].isspace():
            lm = _LANG_LINE_RE.match(line)
            if lm:
                kind = "audio" if lm.group(1) == "AUD" else "subtitle"
                current.streams += [Stream(kind=kind, language="" if lang == "und" else lang)
                                    for lang in lm.group(2).split()]
                continue
            for cm in _CLIP_RE.finditer(line):
                clips.append(cm.group(1) or cm.group(2))
    finish()
    return titles


_DECRYPT_PATTERNS = [
    (re.compile(r"encrypted with AACS, install and configure libaacs", re.I),
     "This disc uses AACS and libaacs is not installed or not configured."),
    (re.compile(r"libaacs can'?t decrypt|aacs.*(fail|error|unable)|unable to (init|open).*aacs", re.I),
     "This disc isn't readable with the open-source stack (libaacs could not decrypt it)."),
    (re.compile(r"encrypted with BD\+|unable to decrypt BD\+|bd\+.*(fail|error)", re.I),
     "This disc's BD+ protection isn't handled by the open-source stack."),
]
_READ_ERROR_RE = re.compile(r"input/output error|read error|error reading|medium error|i/o error|\bEIO\b", re.I)
_NO_DISC_RE = re.compile(r"no medium found|bd_open.*fail|failed to open|no such file", re.I)


def classify_ffmpeg_failure(stderr: str, position: float | None) -> BdripError:
    for pattern, message in _DECRYPT_PATTERNS:
        if pattern.search(stderr):
            return DecryptionError(message, MAKEMKV_SUGGESTION)
    if _READ_ERROR_RE.search(stderr):
        where = format_hms(position) if position is not None else None
        return ReadError(
            "Read error on the disc" + (f" at about {where} into the title" if where else "") + ".",
            "Clean the disc (wipe from the centre outwards) and retry. If it keeps failing at the same point, "
            "try the MakeMKV backend, which retries bad sectors more patiently.",
            position=where,
        )
    if _NO_DISC_RE.search(stderr):
        return NoDiscError("ffmpeg could not open the disc.", "Check that a Blu-ray is inserted and readable (bdrip doctor).")
    tail = "\n".join(stderr.strip().splitlines()[-10:])
    return BdripError("ffmpeg failed while ripping." + (f"\n{tail}" if tail else ""))


class LibblurayBackend(Backend):
    name = "libbluray"

    def __init__(self, size_mbps: float = 40.0):
        self.size_mbps = size_mbps
        # device -> why libaacs/libbdplus can't decrypt the disc last scanned there
        self._problems: dict[str, DecryptionError] = {}

    def available(self) -> tuple[bool, str]:
        missing = [t for t in ("bd_list_titles", "ffmpeg") if proc.which(t) is None]
        if missing:
            return False, "missing " + ", ".join(missing)
        return True, "bd_list_titles and ffmpeg found"

    def disc_info(self, device: str) -> BdInfo | None:
        if proc.which("bd_info") is None:
            return None
        res = proc.run(["bd_info", device], timeout=120, check=False)
        return parse_bd_info(res.stdout + "\n" + res.stderr)

    def scan(self, device: str) -> Disc:
        """List titles. A disc libaacs can't decrypt can still be listed; that
        problem is reported by ``check_readable`` and raised by ``rip``."""
        info = self.disc_info(device)
        self._problems.pop(device, None)
        if info is not None and (problem := decryption_problem(info)):
            self._problems[device] = problem
        try:
            # No -a: libbluray 1.4 prints no clip ids, so let it drop duplicate playlists itself.
            res = proc.run(["bd_list_titles", "-l", "-s", "0", device], timeout=300, check=False)
        except ToolNotFoundError as exc:
            exc.hint = "Install libbluray's tools (Debian/Ubuntu: libbluray-bin, Fedora: libbluray-utils)."
            raise
        titles = parse_bd_list_titles(res.stdout, self.size_mbps)
        if not titles:
            if res.returncode != 0 or _NO_DISC_RE.search(res.stdout + res.stderr):
                raise NoDiscError(
                    f"libbluray could not open a Blu-ray in {device}.",
                    "Check that a Blu-ray (not a DVD) is inserted and that the drive has finished spinning up, "
                    "then run 'bdrip doctor'.",
                )
            raise ToolFailedError(res, "bd_list_titles found no titles on the disc")
        disc = Disc(device=device, backend=self.name, titles=titles,
                    main_title_hint=parse_main_title(res.stdout))
        if device in self._problems:
            disc.notes.append(f"{self._problems[device]} (titles can be listed, but not ripped)")
        if info is not None:
            disc.volume_id = info.volume_id
            disc.name = info.disc_name
            disc.encrypted = bool(info.aacs_detected or info.bdplus_detected)
        else:
            disc.notes.append("bd_info not found: AACS status could not be checked before ripping.")
        return disc

    def check_readable(self, disc: Disc) -> DecryptionError | None:
        return self._problems.get(disc.device)

    def probe_streams(self, disc: Disc, title: Title) -> None:
        if (problem := self.check_readable(disc)):
            raise problem
        data = ffmpeg.ffprobe(["-playlist", title.id, "-i", f"bluray:{disc.device}"], timeout=180)
        title.streams = ffmpeg.streams_from_ffprobe(data)

    def rip_command(self, disc: Disc, title: Title, out: Path) -> list[str]:
        return [
            *ffmpeg.FFMPEG_BASE,
            *ffmpeg.PROBE_INPUT_ARGS,
            "-playlist", title.id,
            "-i", f"bluray:{disc.device}",
            "-map", "0:v", "-map", "0:a?", "-map", "0:s?",
            "-dn", "-ignore_unknown",
            "-c", "copy",
            "-f", "matroska", str(out),
        ]

    def rip(self, disc: Disc, title: Title, workdir: Path, progress: ProgressCallback = no_progress) -> Path:
        if (problem := self.check_readable(disc)):
            raise problem
        out = workdir / f"title{title.number:02d}.mkv"
        parser = ffmpeg.ProgressParser()

        def on_line(line: str) -> None:
            pos = parser.feed(line)
            if pos is not None and title.duration:
                progress(min(pos / title.duration, 1.0), parser.speed and f"{parser.speed}")

        res = proc.stream(self.rip_command(disc, title, out), on_line, idle_timeout=600)
        if res.timed_out:
            raise ReadError(
                f"The drive stopped responding at about {format_hms(parser.position)} into the title.",
                "The disc may be damaged at that point. Clean it and retry, or try the MakeMKV backend.",
                position=format_hms(parser.position),
            )
        if res.returncode != 0:
            raise classify_ffmpeg_failure(res.stderr, parser.position)
        if not out.exists() or out.stat().st_size == 0:
            raise BdripError("ffmpeg finished but produced no output file.", "Run with --backend makemkv or check 'bdrip doctor'.")
        return out
