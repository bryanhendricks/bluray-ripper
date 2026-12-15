# Project Spec: `bdrip` — A Linux Blu-ray (1080p) Ripping Front-End

> **Note:** this is the original plan, kept for reference. The [README](../README.md)
> describes how bdrip works now. The main differences:
> - The Docker image and `docker/makemkv_beta_key.py` fetch MakeMKV's public beta
>   key, which §4.2 rules out.
> - `MSG:5053` (§4.2) turned out to be MakeMKV's offer to start its evaluation
>   period, not an expiry message.

## 1. Goal

Build a Linux command-line tool (with an optional small GUI/web UI later) that makes it easy to rip the main feature, or selected titles, from a standard 1080p Blu-ray disc in a USB Blu-ray drive into MKV files for a local media library (Plex/Jellyfin).

**Scope: 1080p Blu-ray only. 4K UHD is explicitly out of scope.**

The tool is an orchestration layer around existing software. It must **not** implement its own decryption or cryptography. Decryption is delegated to existing libraries or programs.

## 2. Non-Goals

- No custom AACS/BD+ implementation.
- No downloading, bundling, extracting or generating of AACS keys, host certificates or VUK databases. If the user has a `KEYDB.cfg` of their own, the tool reads it through libaacs like any other player would, and nothing more.
- No UHD / AACS 2.x support, no LibreDrive flashing.
- No DVD support (can be added later).
- No distribution features.

## 3. Target Environment

- Linux (develop against a mainstream distro: Debian/Ubuntu or Fedora; ask the user which).
- USB external Blu-ray drive, appearing as `/dev/sr0` and `/dev/sgN`.
- Python 3.10+ for the tool itself.

## 4. Backends

Backends are swappable behind a common interface so the tool works whichever stack the user has installed.

### 4.1 Backend A: `libbluray` + `ffmpeg` (open source)
- Uses `libbluray` (with `libaacs`/`libbdplus` if installed) via `bd_info`, `bd_list_titles` (package `libbluray-bin`) and ffmpeg's `bluray:` protocol.
- Rip command pattern: `ffmpeg -playlist <N> -i bluray:/dev/sr0 -map 0 -c copy out.mkv`
- Note: ffmpeg only lists playlists of 3 minutes or longer, so use `bd_list_titles` for enumeration.
- Works only on discs libaacs can open. Failures must be detected and reported clearly (see §7).

### 4.2 Backend B: `makemkvcon` (proprietary, free beta key or paid licence)
- Enumerate: `makemkvcon -r info dev:/dev/sr0`
- Rip: `makemkvcon --minlength=<seconds> mkv disc:0 <title|all> <outdir>`
- Parse "robot" output (`-r`) for progress and title info.
- The tool must not manage or fetch MakeMKV keys. Detect the "evaluation period expired" message (MSG:5053 and similar) and tell the user to enter the current key via MakeMKV's own UI or `~/.MakeMKV/settings.conf`.

### 4.3 Backend selection
- `--backend auto|libbluray|makemkv`, default `auto`.
- `auto`: use `makemkv` if `makemkvcon` is installed and working, otherwise `libbluray`. If the chosen backend fails to open the disc, offer to retry with the other.

## 5. Features (MVP)

1. **Preflight check (`bdrip doctor`)**: verifies:
   - drive present (`/dev/sr*` and `/dev/sg*`), `sg` kernel module loaded
   - user in the `cdrom`/`optical` group, or has device permissions
   - presence and versions of `ffmpeg`, `bd_info`, `bd_list_titles`, `makemkvcon`, `HandBrakeCLI` (all optional except at least one backend)
   - for the libbluray backend, whether libaacs is installed and a `~/.config/aacs/KEYDB.cfg` exists
   - prints actionable fix suggestions (for example the `modprobe sg` command).
2. **Disc scan (`bdrip scan`)**: lists disc title and all playlists/titles with duration, chapter count, size estimate, and audio/subtitle track summaries.
3. **Main feature detection**: heuristic picks the likely main title: longest duration, ignoring playlists that are near-duplicates (same clip list), and flagging discs with many similar-length playlists as "ambiguous, please choose".
4. **Rip (`bdrip rip`)**:
   - default: main feature only; `--titles 1,3,5` or `--all --min-length 20m` for TV discs
   - output to `<outdir>/<Title> (<Year>)/<Title> (<Year>).mkv` (Plex/Jellyfin friendly); title/year via `--name "Movie (2010)"` or prompt
   - keep all audio and subtitle tracks by default (`--audio-langs`, `--sub-langs` filters optional)
   - progress bar with ETA; handles Ctrl-C by cleaning up partial files
   - verify output with `ffprobe` (duration within tolerance of the playlist duration, expected streams present)
   - eject disc on success (`--no-eject` to disable)
5. **Optional compression (`--compress`)**: post-process using HandBrakeCLI or ffmpeg:
   - default profile: x265 10-bit, CRF/RF 20–22, preset slow, audio passthrough plus an AAC stereo compatibility track, subtitles passthrough, MKV container
   - configurable via the config file; keep the original remux unless `--delete-source`.
6. **Config file**: `~/.config/bdrip/config.toml` (default backend, output dir, compression profile, naming template, minimum title length).

## 6. Suggested Architecture

```
bdrip/
  cli.py            # argparse/typer entrypoint: doctor, scan, rip
  doctor.py         # environment checks
  models.py         # Disc, Title, Stream dataclasses
  backends/
    base.py         # Backend interface: scan(), rip(), name, available()
    libbluray.py    # bd_info/bd_list_titles/ffmpeg implementation
    makemkv.py      # makemkvcon implementation (parse -r output)
  heuristics.py     # main-feature detection
  naming.py         # Plex/Jellyfin path generation
  compress.py       # HandBrakeCLI/ffmpeg post-processing
  verify.py         # ffprobe checks
  config.py
tests/
  fixtures/         # captured sample outputs of bd_list_titles, makemkvcon -r info
  test_*.py
pyproject.toml
README.md
```

- Subprocess calls go through one small wrapper with timeouts, streamed stdout parsing, and structured errors.
- Parsers are tested against captured text fixtures so tests need no disc or drive.
- A later GUI/web UI can be a thin layer over the same Python API (a minimal FastAPI/HTMX page or a GTK/Qt app; decide after the CLI works).

## 7. Error Handling Requirements

Distinguish and report clearly (with suggested next steps) these cases:

- No drive or no disc found; permission denied on `/dev/sr*` or `/dev/sg*`.
- Disc cannot be decrypted by the libbluray backend (for example libaacs reports a missing key or revoked certificate). Say plainly that this disc isn't readable with the open-source stack, and suggest trying the MakeMKV backend. Do not suggest sources for keys.
- MakeMKV evaluation/key expiry message.
- Read errors on scratched discs (retry limits, partial-file cleanup, report the position of the failure).
- Insufficient disk space (check free space against the estimated size before starting).
- Output verification failure (truncated file, wrong duration).

## 8. Testing

- Unit tests for parsers, heuristics, naming and config using fixtures.
- Integration test with mocked subprocesses.
- A manual test checklist for real discs: one older disc, one recent disc, one TV disc with multiple episodes, one disc with decoy/duplicate playlists.

## 9. Documentation

- README with install steps for Debian/Ubuntu and Fedora (packages: `ffmpeg`, `libbluray-bin`/`libbluray`, `libaacs0`, optionally `makemkv` via the user's chosen method, `handbrake-cli`), usage examples, the permission setup (`sudo modprobe sg`, persist with `/etc/modules-load.d/sg.conf`, add the user to `cdrom`/`optical`), and a troubleshooting section.
- A legal note: circumventing disc copy protection may be illegal in some jurisdictions (for example under the US DMCA) even for personal backups. The user is responsible for compliance. The project must not ship or point to key material.

## 10. Milestones

1. `doctor` and `scan` working with the libbluray backend (fixtures plus real drive).
2. `rip` with the libbluray backend, naming and verification.
3. MakeMKV backend with auto-selection and fallback.
4. Compression post-processing and config file.
5. Polish: progress UI, error messages, docs, packaging (`pipx install`).
6. Optional: GUI or web UI.

## 11. Questions for the User Before Starting

- Which Linux distribution and version?
- CLI only, or also a GUI/web UI?
- Is MakeMKV already installed and registered, or should libbluray be the default?
- Preferred output naming, output directory and compression defaults?
