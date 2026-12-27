"""Backend B: makemkvcon in robot mode (``-r``).

bdrip never reads, writes or fetches MakeMKV registration keys. It only
recognises MakeMKV's own "evaluation expired / key / too old" messages and
tells the user to fix registration in MakeMKV itself.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import proc
from ..errors import BdripError, MakeMKVKeyError, NoDiscError, ReadError, ToolFailedError
from ..models import Disc, Stream, Title, normalize_playlist
from ..units import parse_hms
from .base import Backend, ProgressCallback, no_progress

# Attribute ids (makemkvgui apdefs.h)
AP_TYPE, AP_NAME, AP_LANG_CODE, AP_LANG_NAME, AP_CODEC_ID, AP_CODEC_SHORT, AP_CODEC_LONG = 1, 2, 3, 4, 5, 6, 7
AP_CHAPTER_COUNT, AP_DURATION, AP_DISK_SIZE, AP_DISK_SIZE_BYTES = 8, 9, 10, 11
AP_ANGLE_INFO, AP_SOURCE_FILE, AP_CHANNELS, AP_VIDEO_SIZE = 15, 16, 14, 19
AP_STREAM_FLAGS, AP_SEGMENTS_MAP, AP_TREE_INFO, AP_VOLUME_NAME, AP_CHANNEL_LAYOUT = 22, 26, 30, 32, 40
# Stream flag MakeMKV sets on the "forced only" copy it derives from a subtitle track.
STREAM_FLAG_FORCED_ONLY = 0x1000
STREAM_KIND_CODES = {6201: "video", 6202: "audio", 6203: "subtitle"}
STREAM_KIND_NAMES = {"video": "video", "audio": "audio", "subtitles": "subtitle"}

# MSG codes MakeMKV uses for expired evaluation / key / too-old-version notices.
# 5021 (version too old) and 5055 (evaluation expired) are documented by users;
# the others are best guesses, backed up by the text match below.
KEY_CODES = {5021, 5052, 5054, 5055, 5095}
# Informational, not failures (seen on a real first run of MakeMKV 2.0.0):
# 5053 offers to start the evaluation period, 5050 says how many days are left.
MSG_EVAL_OFFER, MSG_EVAL_REMAINING = 5053, 5050
MSG_STARTED = 1005
PRGT_SAVING = "5024"  # PRGT:5024,0,"Saving all titles to MKV files"
_KEY_TEXT_RE = re.compile(
    r"(?:evaluation|trial) period (?:has )?(?:expired|ended)|key (?:has )?expired|"
    r"key is (?:invalid|not valid)|invalid (?:registration )?key|too old|not registered", re.I)
_READ_ERR_RE = re.compile(r"error .*(?:while reading|reading)|read error|medium error|scsi error|hardware error", re.I)
_OFFSET_RE = re.compile(r"offset\s*'?(\d+)'?", re.I)
_SAVED_RE = re.compile(r"(\d+)\s+titles?\s+saved", re.I)
_FAILED_RE = re.compile(r"(\d+)\s+failed", re.I)
_NO_DRIVE_RE = re.compile(r"can'?t find any usable optical drives|failed to open disc|no disc", re.I)

KEY_HINT = ("Enter the current key in MakeMKV's own UI (Help > Register) or set app_Key in "
            "~/.MakeMKV/settings.conf, or update MakeMKV. bdrip does not manage MakeMKV keys. "
            "In the Docker image, run it again to fetch a new key, or rebuild it with "
            "docker build --no-cache to update MakeMKV.")


@dataclass
class Message:
    code: int
    text: str


@dataclass
class Probe:
    ok: bool
    version: str = ""
    key_problem: str | None = None
    detail: str = ""


@dataclass
class RobotOutput:
    messages: list[Message] = field(default_factory=list)
    cinfo: dict[int, str] = field(default_factory=dict)
    tinfo: dict[int, dict[int, str]] = field(default_factory=dict)
    sinfo: dict[int, dict[int, dict[int, tuple[int, str]]]] = field(default_factory=dict)
    drives: list[list[str]] = field(default_factory=list)
    tcount: int | None = None


def split_line(line: str) -> tuple[str, list[str]] | None:
    tag, sep, rest = line.strip().partition(":")
    if not sep or not tag.isupper():
        return None
    try:
        fields = next(csv.reader([rest], escapechar="\\"))
    except (csv.Error, StopIteration):
        return None
    return tag, fields


def parse_robot(text: str) -> RobotOutput:
    out = RobotOutput()
    for line in text.splitlines():
        parsed = split_line(line)
        if not parsed:
            continue
        tag, f = parsed
        try:
            if tag == "MSG" and len(f) >= 4:
                out.messages.append(Message(int(f[0]), f[3]))
            elif tag == "CINFO" and len(f) >= 3:
                out.cinfo[int(f[0])] = f[2]
            elif tag == "TINFO" and len(f) >= 4:
                out.tinfo.setdefault(int(f[0]), {})[int(f[1])] = f[3]
            elif tag == "SINFO" and len(f) >= 5:
                out.sinfo.setdefault(int(f[0]), {}).setdefault(int(f[1]), {})[int(f[2])] = (int(f[3]), f[4])
            elif tag == "DRV":
                out.drives.append(f)
            elif tag == "TCOUNT" and f:
                out.tcount = int(f[0])
        except ValueError:
            continue
    return out


def key_problem(messages: list[Message]) -> str | None:
    for m in messages:
        if m.code in KEY_CODES or _KEY_TEXT_RE.search(m.text):
            return m.text
    return None


def evaluation_note(messages: list[Message]) -> str | None:
    """MakeMKV's "Evaluation version, N day(s) out of M remaining", if it printed one."""
    return next((m.text for m in messages if m.code == MSG_EVAL_REMAINING), None)


def _scan_details(robot: RobotOutput, device: str) -> str:
    """What MakeMKV itself said about a failed scan, for the error message."""
    # DRV:index,visible,enabled,flags,drive name,disc name,device path
    mine = next((d for d in robot.drives if len(d) >= 7 and d[6] == device), None)
    if mine:
        lines = [f"It sees the drive ({mine[4]}) " + (f"and a disc labelled {mine[5]}." if mine[5]
                                                     else "but no disc label.")]
    else:
        lines = ["It doesn't list this drive at all."]
    texts = [m.text for m in robot.messages if m.code not in (MSG_STARTED, MSG_EVAL_OFFER)]
    if texts:
        lines += ["MakeMKV's messages:"] + [f"  {t}" for t in texts[-8:]]
    return "\n".join(f"    {line}" for line in lines)


def _stream(attrs: dict[int, tuple[int, str]]) -> Stream | None:
    code, value = attrs.get(AP_TYPE, (0, ""))
    kind = STREAM_KIND_CODES.get(code) or STREAM_KIND_NAMES.get(value.strip().lower())
    if not kind:
        return None
    get = lambda k: attrs.get(k, (0, ""))[1]  # noqa: E731
    channels = get(AP_CHANNELS)
    desc = get(AP_CODEC_LONG) or get(AP_CODEC_SHORT) or get(AP_NAME)
    if kind == "audio" and get(AP_CHANNEL_LAYOUT):
        desc = f"{desc} {get(AP_CHANNEL_LAYOUT)}".strip()
    flags = get(AP_STREAM_FLAGS)
    forced_only = kind == "subtitle" and (
        (flags.isdigit() and bool(int(flags) & STREAM_FLAG_FORCED_ONLY)) or "(forced only)" in get(AP_TREE_INFO))
    if forced_only:
        desc = f"{desc} (forced only)"
    return Stream(
        kind=kind,
        codec=get(AP_CODEC_ID) or get(AP_CODEC_SHORT),
        language=get(AP_LANG_CODE),
        description=desc,
        channels=int(channels) if channels.isdigit() else None,
        resolution=get(AP_VIDEO_SIZE),
        derived=forced_only,
    )


def parse_info(text: str, device: str) -> Disc:
    robot = parse_robot(text)
    problem = key_problem(robot.messages)
    if problem:
        raise MakeMKVKeyError(f"MakeMKV refuses to run: {problem}", KEY_HINT)
    disc = Disc(device=device, backend="makemkv",
                volume_id=robot.cinfo.get(AP_VOLUME_NAME, ""), name=robot.cinfo.get(AP_NAME, ""))
    if (note := evaluation_note(robot.messages)):
        disc.notes.append(f"MakeMKV: {note}")
    if robot.tcount and len(robot.tinfo) < robot.tcount:
        disc.notes.append(f"MakeMKV announced {robot.tcount} titles but listed only {len(robot.tinfo)}; "
                          "the drive may have dropped out during the scan. Scan again before ripping.")
    for tid in sorted(robot.tinfo):
        attrs = robot.tinfo[tid]
        try:
            duration = parse_hms(attrs.get(AP_DURATION, "0"))
        except ValueError:
            duration = 0.0
        source = attrs.get(AP_SOURCE_FILE, "")
        size = attrs.get(AP_DISK_SIZE_BYTES, "")
        segments = attrs.get(AP_SEGMENTS_MAP, "")
        streams = [s for sid in sorted(robot.sinfo.get(tid, {}))
                   if (s := _stream(robot.sinfo[tid][sid])) is not None]
        disc.titles.append(Title(
            number=tid + 1,
            id=str(tid),
            duration=duration,
            playlist=normalize_playlist(source) if source.lower().endswith(".mpls") else (source or None),
            chapters=int(attrs.get(AP_CHAPTER_COUNT, "0") or 0),
            size_bytes=int(size) if size.isdigit() else None,
            size_is_estimate=False,
            clips=tuple(c.strip() for c in re.split(r"[,\s]+", segments) if c.strip()),
            streams=streams,
        ))
    if not disc.titles:
        texts = " ".join(m.text for m in robot.messages)
        if _NO_DRIVE_RE.search(texts) or robot.tcount == 0:
            raise NoDiscError(
                f"MakeMKV found no readable Blu-ray in {device}.\n{_scan_details(robot, device)}",
                "Reinsert the disc, wait until the drive goes quiet and try again, then try another disc. "
                "'bdrip doctor' checks the drive and its permissions but doesn't try to open the disc.")
    return disc


class MakeMKVBackend(Backend):
    name = "makemkv"

    def __init__(self) -> None:
        self._probe: Probe | None = None

    def probe(self) -> Probe:
        """Check makemkvcon starts and isn't blocked by registration. Doesn't need a disc."""
        if self._probe is not None:
            return self._probe
        if proc.which("makemkvcon") is None:
            self._probe = Probe(False, detail="makemkvcon not found")
            return self._probe
        try:
            res = proc.run(["makemkvcon", "-r", "--cache=1", "info", "disc:9999"], timeout=60, check=False)
        except BdripError as exc:
            self._probe = Probe(False, detail=str(exc))
            return self._probe
        robot = parse_robot(res.stdout)
        version = next((m.text.removesuffix(" started") for m in robot.messages if m.code == 1005), "")
        problem = key_problem(robot.messages)
        ok = bool(version) and problem is None
        detail = "" if ok else (problem or (res.stderr.strip().splitlines() or ["no version banner"])[-1])
        self._probe = Probe(ok, version, problem, detail)
        return self._probe

    def available(self) -> tuple[bool, str]:
        p = self.probe()
        return p.ok, p.version if p.ok else p.detail

    def scan(self, device: str) -> Disc:
        res = proc.run(["makemkvcon", "-r", "--minlength=0", "info", f"dev:{device}"], timeout=1800, check=False)
        disc = parse_info(res.stdout, device)
        if not disc.titles:
            raise ToolFailedError(res, "MakeMKV found no titles on the disc")
        return disc

    def rip_command(self, disc: Disc, title: Title, workdir: Path) -> list[str]:
        # --minlength must match the scan so title indices line up.
        return ["makemkvcon", "-r", "--progress=-same", "--minlength=0",
                "mkv", f"dev:{disc.device}", title.id, str(workdir)]

    def rip(self, disc: Disc, title: Title, workdir: Path, progress: ProgressCallback = no_progress) -> Path:
        messages: list[Message] = []
        stage = [""]
        # makemkvcon re-scans the disc before saving and its PRGV counter runs
        # once for each, so only the saving pass is reported.
        saving = [False]

        def on_line(line: str) -> None:
            parsed = split_line(line)
            if not parsed:
                return
            tag, f = parsed
            if tag == "PRGT" and len(f) >= 3:
                saving[0] = f[0] == PRGT_SAVING or "saving" in f[2].lower()
            if tag == "PRGV" and len(f) >= 3 and saving[0]:
                try:
                    total, maximum = int(f[1]), int(f[2])
                except ValueError:
                    return
                if maximum:
                    progress(total / maximum, stage[0])
            elif tag in ("PRGT", "PRGC") and len(f) >= 3:
                stage[0] = f[2]
            elif tag == "MSG" and len(f) >= 4:
                try:
                    messages.append(Message(int(f[0]), f[3]))
                except ValueError:
                    pass

        res = proc.stream(self.rip_command(disc, title, workdir), on_line, idle_timeout=900)

        problem = key_problem(messages)
        if problem:
            raise MakeMKVKeyError(f"MakeMKV refuses to run: {problem}", KEY_HINT)
        outputs = sorted(workdir.glob("*.mkv"), key=lambda p: p.stat().st_size, reverse=True)
        saved = failed = None
        for m in messages:
            if (s := _SAVED_RE.search(m.text)):
                saved = int(s.group(1))
                f = _FAILED_RE.search(m.text)
                failed = int(f.group(1)) if f else 0
        read_errors = [m.text for m in messages if _READ_ERR_RE.search(m.text)]

        if res.timed_out or failed or saved == 0 or not outputs or (res.returncode != 0 and saved is None):
            if read_errors or res.timed_out:
                offsets = [o.group(1) for t in read_errors if (o := _OFFSET_RE.search(t))]
                where = f"byte offset {offsets[-1]}" if offsets else None
                last = read_errors[-1] if read_errors else "the drive stopped responding"
                raise ReadError(
                    f"Read error while ripping title {title.number}" + (f" at {where}" if where else "")
                    + f": {last}",
                    "Clean the disc and retry. MakeMKV's own retry count can be raised in its preferences.",
                    position=where)
            if _NO_DRIVE_RE.search(" ".join(m.text for m in messages)):
                raise NoDiscError(
                    f"MakeMKV lost the drive or disc at {disc.device} while ripping title {title.number}.",
                    "Check the USB connection (dmesg | tail) and that the disc is still in the drive, then retry.")
            details = "\n".join(f"    {m.text}" for m in messages[-8:])
            raise BdripError(f"MakeMKV failed to rip title {title.number}." + (f"\n{details}" if details else ""))
        return outputs[0]
