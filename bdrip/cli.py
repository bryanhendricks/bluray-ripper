"""Command-line entry point: bdrip doctor | scan | rip | compress | config."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__, config, doctor, heuristics, ripper
from . import compress as compress_mod
from .errors import BdripError, ConfigError
from .tracks import parse_langs
from .ui import UI
from .units import format_hms, format_size, parse_length

LEGAL = ("Note: circumventing copy protection may be illegal where you live (e.g. under the US DMCA), even for "
         "personal backups. You are responsible for compliance.")


def _length(text: str) -> float:
    try:
        return parse_length(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bdrip", description="Rip 1080p Blu-ray discs to MKV for Plex/Jellyfin.",
                                epilog=LEGAL)
    p.add_argument("--version", action="version", version=f"bdrip {__version__}")
    p.add_argument("--config", type=Path, help=f"config file (default: {config.config_path()})")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="check drive, permissions and installed tools")

    def disc_args(sp):
        sp.add_argument("-d", "--device", help="optical drive (default from config: /dev/sr0)")
        sp.add_argument("-b", "--backend", choices=config.BACKENDS, help="default from config: auto")
        sp.add_argument("-y", "--yes", action="store_true", help="answer yes to prompts, accept best guesses")

    sp = sub.add_parser("scan", help="list the titles on the disc")
    disc_args(sp)
    sp.add_argument("--min-length", type=_length, help="hide shorter titles (default from config: 2m; 0 = all)")
    sp.add_argument("--streams", action="store_true", help="show audio/subtitle tracks (slower with libbluray)")
    sp.add_argument("--json", action="store_true", help="machine-readable output")
    sp.add_argument("--dump-raw", type=Path, metavar="DIR",
                    help="save the raw output of bd_info/bd_list_titles/makemkvcon to DIR (for bug reports/fixtures)")

    sp = sub.add_parser("rip", help="rip the main feature or selected titles")
    disc_args(sp)
    sel = sp.add_mutually_exclusive_group()
    sel.add_argument("-t", "--titles", help="titles from 'bdrip scan': 1,3,5 or 2-4 or 00800.mpls")
    sel.add_argument("-a", "--all", action="store_true", help="every distinct title >= --min-length (TV discs)")
    sp.add_argument("--min-length", type=_length, help="for --all and main-feature detection (default: 20m)")
    sp.add_argument("-n", "--name", help='"Movie Title (2010)" (prompted if omitted)')
    sp.add_argument("-o", "--output-dir", type=Path, help="library root (default from config: ~/Videos/Movies)")
    sp.add_argument("--tv", action="store_true", help="name files 'Show/Season NN/Show - SNNEMM.mkv'")
    sp.add_argument("--season", type=int, default=1)
    sp.add_argument("--first-episode", type=int, default=1, help="episode number of the first ripped title")
    sp.add_argument("--audio-langs", help="keep only these audio languages, e.g. eng,ger")
    sp.add_argument("--sub-langs", help="keep only these subtitle languages, e.g. eng")
    sp.add_argument("--no-eject", action="store_true", help="leave the disc in the drive")
    sp.add_argument("--no-verify", action="store_true", help="skip the ffprobe check of the output")
    sp.add_argument("--compress", action=argparse.BooleanOptionalAction, default=None,
                    help="re-encode after ripping (x265 by default, see config)")
    sp.add_argument("--delete-source", action="store_true", default=None,
                    help="with --compress: delete the remux, keep only the compressed file")
    sp.add_argument("--overwrite", action="store_true", help="replace existing output files")
    sp.add_argument("--dry-run", action="store_true", help="scan and show what would be ripped, then stop")

    sp = sub.add_parser("compress", help="re-encode existing MKV files with the compression profile")
    sp.add_argument("files", nargs="+", type=Path)
    sp.add_argument("--delete-source", action="store_true", default=None)

    sp = sub.add_parser("config", help="show or create the config file")
    g = sp.add_mutually_exclusive_group()
    g.add_argument("--init", action="store_true", help="write a default config file")
    g.add_argument("--path", action="store_true", help="print the config file path")
    return p


STATUS_LABEL = {doctor.OK: " OK ", doctor.WARN: "WARN", doctor.FAIL: "FAIL", doctor.INFO: "info"}


def cmd_doctor(args, cfg, ui) -> int:
    checks = doctor.run_checks()
    for c in checks:
        print(f"[{STATUS_LABEL[c.status]}] {c.name}: {c.detail}")
        if c.fix and c.status != doctor.OK:
            print(f"        fix: {c.fix}")
    failed = [c for c in checks if c.status == doctor.FAIL]
    print()
    print(f"{len(failed)} problem(s) found." if failed else "Everything needed is in place.")
    return 1 if failed else 0


def cmd_scan(args, cfg, ui) -> int:
    device = args.device or cfg.device
    if args.dump_raw:
        for f in ripper.capture_raw(device, args.dump_raw):
            ui.info(f"wrote {f}")
        return 0
    backend, disc = ripper.scan_disc(device, args.backend or cfg.backend, cfg, ui)
    min_len = args.min_length if args.min_length is not None else cfg.scan_min_length_seconds
    shown = [t for t in disc.titles if t.duration >= min_len]
    if args.streams:
        for t in shown:
            if not t.streams:
                try:
                    backend.probe_streams(disc, t)
                except BdripError as exc:
                    ui.warn(f"could not probe title #{t.number}: {exc}")

    dupes = heuristics.duplicate_map(disc.titles)
    play_all = heuristics.play_all_numbers(heuristics.dedupe(disc.titles))
    mf = heuristics.detect_main_feature(disc.titles, cfg.min_length_seconds, disc.main_title_hint)

    if args.json:
        out = asdict(disc)
        out["main_feature"] = {"number": mf.title.number if mf.title else None, "ambiguous": mf.ambiguous,
                               "reason": mf.reason, "contenders": [t.number for t in mf.contenders]}
        out["duplicates"] = dupes
        print(json.dumps(out, indent=2))
        return 0

    print(f"Disc: {disc.display_name}" + (f"  [{disc.volume_id}]" if disc.volume_id and disc.name else ""))
    print(f"Device: {device}   Backend: {backend.name}"
          + ("   Encrypted: yes" if disc.encrypted else ""))
    for note in disc.notes:
        ui.warn(note)
    print()
    print(f"{'#':>3}  {'Playlist':<11} {'Length':>8} {'Ch':>3} {'Size':>9}  {'V':>1} {'A':>2} {'S':>2}  "
          f"{'Languages':<22} Notes")
    for t in shown:
        notes = []
        if mf.title is t:
            notes.append("main feature?" if mf.ambiguous else "main feature")
        elif mf.ambiguous and t in mf.contenders:
            notes.append("candidate")
        if t.number in dupes:
            notes.append(f"duplicate of #{dupes[t.number]}")
        if t.number in play_all:
            notes.append("play-all")
        if heuristics.is_loop(t):
            notes.append("repeating clips (menu loop?)")
        if t.angles > 1:
            notes.append(f"{t.angles} angles")
        size = ("~" if t.size_is_estimate else "") + format_size(t.size_bytes)
        cnt = lambda k: "?" if t.count(k) is None else str(t.count(k))  # noqa: E731
        print(f"{t.number:>3}  {t.playlist or '-':<11} {format_hms(t.duration):>8} {t.chapters:>3} {size:>9}  "
              f"{cnt('video'):>1} {cnt('audio'):>2} {cnt('subtitle'):>2}  {language_summary(t):<22} "
              f"{', '.join(notes)}".rstrip())
        if args.streams:
            for s in t.streams:
                if s.kind != "video":
                    print(f"{'':>17}{s.kind:<9} {s.summary()}")
    hidden = len(disc.titles) - len(shown)
    if hidden:
        print(f"\n({hidden} title(s) shorter than {format_hms(min_len)} hidden; use --min-length 0 to show all)")
    if mf.ambiguous and mf.title:
        print(f"\nMain feature is ambiguous: {mf.reason}.")
        print(f"Pick one with: bdrip rip --titles N   (best guess: #{mf.title.number})")
    return 0


def language_summary(t) -> str:
    """'A:eng,fra S:eng,fra,spa' -- distinct languages per kind, in disc order."""
    parts = []
    for kind, label in (("audio", "A"), ("subtitle", "S")):
        langs = list(dict.fromkeys(s.language or "und" for s in t.streams_of(kind)))
        if langs:
            parts.append(f"{label}:{','.join(langs)}")
    return " ".join(parts)


def cmd_rip(args, cfg, ui) -> int:
    opts = ripper.RipOptions(
        device=args.device or cfg.device,
        backend=args.backend or cfg.backend,
        output_dir=args.output_dir,
        selectors=ripper.parse_title_selector(args.titles) if args.titles else None,
        all_titles=args.all,
        min_length=args.min_length,
        name=args.name,
        tv=args.tv,
        season=args.season,
        first_episode=args.first_episode,
        audio_langs=parse_langs(args.audio_langs),
        sub_langs=parse_langs(args.sub_langs),
        eject=False if args.no_eject else None,
        verify=False if args.no_verify else None,
        compress=args.compress,
        delete_source=args.delete_source,
        overwrite=args.overwrite,
        dry_run=args.dry_run,
    )
    results = ripper.rip(opts, cfg, ui)
    if opts.dry_run:
        print("Dry run: nothing was ripped.")
        return 0
    failed = [r for r in results if r.error]
    print()
    for r in results:
        if r.error:
            print(f"FAILED  #{r.title.number}: {r.error}")
            if r.error.hint:
                print(f"        hint: {r.error.hint}")
        else:
            for f in (r.path, r.compressed):
                if f:
                    print(f"OK      #{r.title.number}: {f}")
        for w in r.warnings:
            print(f"        warning: {w}")
    return failed[0].error.exit_code if failed else 0


def cmd_compress(args, cfg, ui) -> int:
    delete = cfg.compress.delete_source if args.delete_source is None else args.delete_source
    for src in args.files:
        if not src.is_file():
            raise BdripError(f"no such file: {src}")
        bar = ui.progress(f"Compressing {src.name}")
        out = compress_mod.compress(src, cfg.compress, bar)
        bar.done(f"-> {out.name}")
        if delete:
            out.replace(src)
            out = src
        print(out)
    return 0


def cmd_config(args, cfg, ui) -> int:
    path = args.config or config.config_path()
    if args.path:
        print(path)
    elif args.init:
        if path.exists():
            raise ConfigError(f"{path} already exists", "Edit it, or delete it first.")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(config.DEFAULT_CONFIG_TOML, encoding="utf-8")
        print(f"wrote {path}")
    else:
        print(f"# {path}" + ("" if path.exists() else " (not present; defaults shown)"))
        print(json.dumps(asdict(cfg), indent=2))
    return 0


COMMANDS = {"doctor": cmd_doctor, "scan": cmd_scan, "rip": cmd_rip, "compress": cmd_compress, "config": cmd_config}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    ui = UI(assume_yes=getattr(args, "yes", False))
    try:
        cfg = config.load(args.config)
        return COMMANDS[args.command](args, cfg, ui)
    except BdripError as exc:
        print(f"error: {exc}", file=sys.stderr)
        if exc.hint:
            print(f"hint: {exc.hint}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        print("\nInterrupted. Partial files were removed.", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
