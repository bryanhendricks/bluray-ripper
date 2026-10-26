"""Orchestration API used by the CLI (and by a future GUI/web UI)."""

from __future__ import annotations

import os
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import compress as compress_mod
from . import drive, heuristics, naming, tracks, verify
from .backends.base import Backend
from .backends.libbluray import LibblurayBackend
from .backends.makemkv import MakeMKVBackend
from .config import Config
from .errors import (
    BackendUnavailableError,
    BdripError,
    DecryptionError,
    InsufficientSpaceError,
    MakeMKVKeyError,
    NoDiscError,
    ReadError,
    SelectionError,
    ToolFailedError,
    VerificationError,
)
from .models import Disc, Title
from .ui import UI
from .units import format_hms, format_size, parse_length

# Errors after which trying the other backend makes sense.
FALLBACK_ERRORS = (DecryptionError, MakeMKVKeyError, ToolFailedError, NoDiscError)
SPACE_MARGIN = 1.05


def make_backend(name: str, cfg: Config) -> Backend:
    if name == "libbluray":
        return LibblurayBackend(size_mbps=cfg.size_estimate_mbps)
    if name == "makemkv":
        return MakeMKVBackend()
    raise ValueError(name)


def backend_order(requested: str, cfg: Config) -> list[Backend]:
    """Backends to try, most preferred first. Only usable ones are returned."""
    if requested != "auto":
        b = make_backend(requested, cfg)
        ok, why = b.available()
        if not ok:
            raise BackendUnavailableError(f"The {requested} backend is not usable: {why}", "Run 'bdrip doctor'.")
        others = [make_backend(n, cfg) for n in ("libbluray", "makemkv") if n != requested]
        return [b] + [o for o in others if o.available()[0]]
    order = [make_backend("makemkv", cfg), make_backend("libbluray", cfg)]
    usable = [b for b in order if b.available()[0]]
    if not usable:
        raise BackendUnavailableError(
            "No usable backend: install ffmpeg + libbluray tools, or MakeMKV.", "Run 'bdrip doctor' for details.")
    return usable


def scan_disc(device: str, requested: str, cfg: Config, ui: UI, for_rip: bool = False) -> tuple[Backend, Disc]:
    """Scan with the preferred backend; on failure, offer the other one (per ``cfg.fallback``).

    With ``for_rip``, a disc the backend can list but not rip (libaacs can't
    decrypt it) also counts as a failure. Without it, such a disc is returned
    with the problem in ``disc.notes``.
    """
    drive.ensure_disc(device)
    backends = backend_order(requested, cfg)
    first_error: BdripError | None = None
    for i, backend in enumerate(backends):
        if i > 0:
            assert first_error is not None
            allowed = cfg.fallback == "always" or (
                cfg.fallback == "ask" and ui.confirm(f"Retry with the {backend.name} backend?", default=True))
            if not allowed:
                break
        ui.info(f"Scanning {device} with the {backend.name} backend...")
        try:
            disc = backend.scan(device)
            if for_rip and (problem := backend.check_readable(disc)):
                raise problem
            return backend, disc
        except FALLBACK_ERRORS as exc:
            if i < len(backends) - 1:  # otherwise it is reported once, as the final error
                ui.warn(f"{backend.name}: {exc}")
            first_error = first_error or exc
    assert first_error is not None
    raise first_error


def parse_title_selector(text: str) -> list[str]:
    """'1,3,5' / '2-4' / '00800.mpls' -> list of selectors."""
    out = []
    for part in (p.strip() for p in text.split(",")):
        if not part:
            continue
        if "-" in part and not part.lower().endswith(".mpls"):
            lo, _, hi = part.partition("-")
            if not (lo.isdigit() and hi.isdigit()) or int(lo) > int(hi):
                raise SelectionError(f"bad title range {part!r}")
            out += [str(n) for n in range(int(lo), int(hi) + 1)]
        else:
            out.append(part)
    return out


def select_titles(disc: Disc, *, selectors: list[str] | None, all_titles: bool, min_length: float,
                  ui: UI) -> list[Title]:
    if selectors:
        picked = []
        for sel in selectors:
            t = disc.title_by_playlist(sel) if sel.lower().endswith(".mpls") else (
                disc.title_by_number(int(sel)) if sel.isdigit() else None)
            if t is None:
                raise SelectionError(f"no title {sel!r} on this disc", "Run 'bdrip scan' to see the titles.")
            if t not in picked:
                picked.append(t)
        return picked
    if all_titles:
        picked = heuristics.titles_over(disc.titles, min_length)
        if not picked:
            raise SelectionError(f"no titles of at least {format_hms(min_length)}",
                                 "Lower --min-length or pick titles with --titles.")
        return picked

    mf = heuristics.detect_main_feature(disc.titles, min_length, disc.main_title_hint)
    if mf.title is None:
        raise SelectionError("could not find a main feature", "Pick titles with --titles (see 'bdrip scan').")
    if not mf.ambiguous:
        return [mf.title]
    ui.warn(f"main feature is ambiguous: {mf.reason}.")
    for t in mf.contenders[:15]:
        ui.info(f"  #{t.number:<4} {t.playlist or '':<11} {format_hms(t.duration)}  {t.chapters} chapters")
    if ui.assume_yes:
        ui.info(f"Using best guess #{mf.title.number} (--yes).")
        return [mf.title]
    if not ui.interactive:
        raise SelectionError(f"main feature is ambiguous: {mf.reason}",
                             f"Choose with --titles N (best guess: #{mf.title.number}), or pass --yes to accept it.")
    answer = ui.ask("Which title is the main feature?", str(mf.title.number))
    t = disc.title_by_number(int(answer)) if answer.isdigit() else disc.title_by_playlist(answer)
    if t is None:
        raise SelectionError(f"no title {answer!r} on this disc")
    return [t]


@dataclass
class RipOptions:
    device: str
    backend: str = "auto"
    output_dir: Path | None = None
    selectors: list[str] | None = None
    all_titles: bool = False
    min_length: float | None = None
    name: str | None = None
    tv: bool = False
    season: int = 1
    first_episode: int = 1
    audio_langs: list[str] | None = None
    sub_langs: list[str] | None = None
    eject: bool | None = None
    verify: bool | None = None
    compress: bool | None = None
    delete_source: bool | None = None
    overwrite: bool = False
    dry_run: bool = False


@dataclass
class RipResult:
    title: Title
    path: Path | None = None
    compressed: Path | None = None
    error: BdripError | None = None
    warnings: list[str] = field(default_factory=list)


def plan_paths(titles: list[Title], media: naming.MediaName, opts: RipOptions, cfg: Config,
               output_dir: Path) -> list[tuple[Title, Path]]:
    if opts.tv:
        return [(t, naming.tv_path(output_dir, media, cfg.tv_template, opts.season, opts.first_episode + i))
                for i, t in enumerate(titles)]
    if len(titles) == 1:
        return [(titles[0], naming.movie_path(output_dir, media, cfg.movie_template))]
    return [(t, naming.multi_path(output_dir, media, cfg.multi_template, t.number)) for t in titles]


def check_space(output_dir: Path, needed: int) -> None:
    probe = output_dir
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    if free < needed * SPACE_MARGIN:
        raise InsufficientSpaceError(
            f"Not enough free space in {output_dir}: need about {format_size(needed * SPACE_MARGIN)}, "
            f"have {format_size(free)}.",
            "Free up space, choose another --output-dir, or rip fewer titles.")


def resolve_name(disc: Disc, opts: RipOptions, ui: UI) -> naming.MediaName:
    if opts.name:
        return naming.parse_name(opts.name)
    suggestion = naming.suggest_name(disc.name, disc.volume_id)
    answer = ui.ask("Title and year, e.g. 'Movie (2010)'", suggestion.name)
    media = naming.parse_name(answer)
    if not opts.tv and media.year is None and not ui.interactive:
        ui.warn("no year in the name; Plex/Jellyfin match movies more reliably with --name \"Title (Year)\"")
    return media


def rip_title(backend: Backend, disc: Disc, title: Title, dest: Path, opts: RipOptions, cfg: Config,
              ui: UI) -> RipResult:
    """Rip one title to ``dest``. Work happens in a hidden temp dir next to
    ``dest`` (same filesystem, so the final move is atomic), which is always
    removed afterwards, including on Ctrl-C."""
    result = RipResult(title)
    dest.parent.mkdir(parents=True, exist_ok=True)
    workdir = dest.parent / f".bdrip-tmp-{title.number}-{uuid.uuid4().hex[:8]}"
    workdir.mkdir()
    try:
        produced = None
        for attempt in range(cfg.read_retries + 1):
            bar = ui.progress(f"Ripping #{title.number} ({format_hms(title.duration)})")
            try:
                produced = backend.rip(disc, title, workdir, bar)
                bar.done("ripped")
                break
            except ReadError as exc:
                bar.done("failed")
                for f in workdir.iterdir():
                    f.unlink(missing_ok=True)
                if attempt >= cfg.read_retries:
                    raise
                ui.warn(f"{exc} Retrying ({attempt + 1}/{cfg.read_retries})...")
        assert produced is not None

        filtered = workdir / "filtered.mkv"
        bar = ui.progress("Filtering tracks")
        plan = tracks.filter_tracks(produced, filtered, opts.audio_langs, opts.sub_langs, bar)
        if plan is not None:
            result.warnings += plan.warnings
            if plan.dropped:
                bar.done(f"dropped {plan.dropped} track(s)")
                produced.unlink()
                produced = filtered

        do_verify = cfg.verify if opts.verify is None else opts.verify
        if do_verify:
            filtered_out = plan is not None and plan.dropped > 0
            vr = verify.verify_output(
                produced, title, cfg.verify_tolerance_seconds, cfg.verify_tolerance_percent,
                expect_audio=None if filtered_out else title.count("audio"),
                expect_subtitles=None if filtered_out else title.count("subtitle"))
            result.warnings += vr.warnings
            if not vr.ok:
                kept = dest.with_name(dest.stem + ".unverified.mkv")
                os.replace(produced, kept)
                raise VerificationError(
                    f"Output verification failed for title #{title.number}: " + "; ".join(vr.problems),
                    f"The file was kept as {kept} for inspection. A short file usually means a read error; "
                    f"clean the disc and retry, or try the other backend. Use --no-verify to skip this check.")
        os.replace(produced, dest)
        result.path = dest
        return result
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def rip(opts: RipOptions, cfg: Config, ui: UI) -> list[RipResult]:
    backend, disc = scan_disc(opts.device, opts.backend, cfg, ui, for_rip=True)
    for note in disc.notes:
        ui.warn(note)
    min_length = opts.min_length if opts.min_length is not None else parse_length(cfg.min_length)
    titles = select_titles(disc, selectors=opts.selectors, all_titles=opts.all_titles,
                           min_length=min_length, ui=ui)
    media = resolve_name(disc, opts, ui)
    output_dir = opts.output_dir or cfg.output_path
    planned = plan_paths(titles, media, opts, cfg, output_dir)

    existing = [p for _, p in planned if p.exists()]
    if existing and not opts.overwrite:
        raise BdripError(f"Output already exists: {existing[0]}", "Use --overwrite to replace it, or a different --name.")

    needed = sum(t.size_bytes or 0 for t in titles)
    do_compress = cfg.compress_by_default if opts.compress is None else opts.compress
    ui.info(f"Disc: {disc.display_name}  (backend: {backend.name})")
    for t, p in planned:
        size = ("~" if t.size_is_estimate else "") + format_size(t.size_bytes)
        ui.info(f"  #{t.number} {t.playlist or ''} {format_hms(t.duration)} {size} -> {p}")
    if opts.dry_run:
        return [RipResult(t, p) for t, p in planned]
    check_space(output_dir, needed)

    results = []
    for title, dest in planned:
        try:
            results.append(rip_title(backend, disc, title, dest, opts, cfg, ui))
        except (ReadError, VerificationError, ToolFailedError) as exc:
            # One bad title shouldn't stop a TV disc; report it at the end.
            results.append(RipResult(title, error=exc))
            if len(planned) == 1:
                raise
            ui.warn(f"title #{title.number} failed: {exc}")

    ok = all(r.error is None for r in results)
    do_eject = cfg.eject if opts.eject is None else opts.eject
    if ok and do_eject:
        if drive.eject(opts.device):
            ui.info("Disc ejected.")
        else:
            ui.warn("could not eject the disc (is 'eject' installed?)")

    if do_compress:
        delete_source = cfg.compress.delete_source if opts.delete_source is None else opts.delete_source
        for r in results:
            if r.path is None:
                continue
            bar = ui.progress(f"Compressing {r.path.name}")
            r.compressed = compress_mod.compress(r.path, cfg.compress, bar)
            bar.done(f"-> {r.compressed.name}")
            if delete_source:
                # The compressed copy takes over the library file name.
                os.replace(r.compressed, r.path)
                r.compressed, r.path = r.path, None
    return results


RAW_COMMANDS = {
    "bd_info.txt": ["bd_info", "{device}"],
    "bd_list_titles.txt": ["bd_list_titles", "-l", "-s", "0", "{device}"],
    "bd_list_titles_all.txt": ["bd_list_titles", "-a", "-l", "-s", "0", "{device}"],
    "makemkv_info.txt": ["makemkvcon", "-r", "--minlength=0", "info", "dev:{device}"],
}


def capture_raw(device: str, outdir: Path) -> list[Path]:
    """Save raw tool output for bug reports and new test fixtures."""
    from . import proc

    drive.ensure_disc(device)
    outdir.mkdir(parents=True, exist_ok=True)
    written = []
    for filename, template in RAW_COMMANDS.items():
        cmd = [part.format(device=device) for part in template]
        if proc.which(cmd[0]) is None:
            continue
        res = proc.run(cmd, timeout=1800, check=False)
        path = outdir / filename
        path.write_text(res.stdout + ("\n# --- stderr ---\n" + res.stderr if res.stderr.strip() else ""),
                        encoding="utf-8")
        written.append(path)
    return written
