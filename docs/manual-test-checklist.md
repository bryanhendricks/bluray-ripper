# Manual test checklist (real discs)

Run on each target distro (Debian/Ubuntu and Fedora), once per backend where
the backend can read the disc. Record the disc, the backend and the result.

**Done so far (October 2026):** *Iron Man* disc 1, MakeMKV 2.0.0, Ubuntu under
WSL2. `doctor`, `scan`, a short extra and the full film passed in the Docker
image, with verification and eject. Everything else here is still to do on a
real disc. The boxes are left empty so the list can be reused.

## Docker image

- [ ] A fresh clone builds by following the README's quick start
- [ ] `scripts/docker-bdrip.sh doctor` fetches the beta key and passes
- [ ] `scripts/docker-bdrip.sh rip --name "..."` saves files owned by your user, and the disc ejects
- [ ] `BDRIP_OUTPUT` and `BDRIP_DEVICE` are respected

## Setup

- [ ] `bdrip doctor` with the drive unplugged reports no drive and how to fix it
- [ ] `bdrip doctor` with the drive plugged in and no disc shows status `no_disc`
- [ ] Without the `sg` module loaded, doctor prints the `modprobe sg` fix
- [ ] As a user outside the `cdrom` group, doctor reports the permission problem and `usermod` fix
- [ ] `bdrip scan` with the tray open or no disc gives a clear message (exit code 3)

## Discs

For each disc, save the raw tool output with `bdrip scan --dump-raw ./capture-<disc>`
and consider adding it to `tests/fixtures/`.

### 1. Older disc (pre-2010, single main feature)
- [ ] `scan` marks the right title as main feature, not ambiguous
- [ ] `rip --name "..."` produces `<Title> (<Year>)/<Title> (<Year>).mkv`
- [ ] Progress bar and ETA update; the duration check passes; the disc ejects
- [ ] The file plays in Plex/Jellyfin with every audio and subtitle track

### 2. Recent disc (newer AACS MKB)
- [ ] libbluray: either rips, or fails with "isn't readable with the open-source stack" and offers MakeMKV
- [ ] Fallback to MakeMKV (answer yes at the prompt) completes the rip
- [ ] `--backend libbluray` with `fallback = "never"` exits with code 5 and the hint

### 3. TV disc with several episodes
- [ ] `scan` marks the "play all" playlist
- [ ] `rip --all --tv --season 1 --name "Show"` rips each episode once, as `Show - S01E01.mkv` and onwards
- [ ] Episode order matches the disc's order (otherwise use `--titles` in the right order)

### 4. Disc with decoy / duplicate playlists
- [ ] `scan` flags the main feature as ambiguous, lists candidates, marks duplicates
- [ ] `rip` without `--titles` in a script (not a TTY) exits with code 2 and a hint
- [ ] `rip --titles N` with the correct playlist (checked against an online disc database) produces a correct file

## Failure handling
- [ ] Ctrl-C during a rip: no `.bdrip-tmp-*` folder or partial file remains; exit code 130
- [ ] Output dir on a nearly full disk: fails before ripping with "Not enough free space"
- [ ] Scratched disc: read error reported with position; retry happens; partial files removed
- [ ] MakeMKV with an expired key: doctor and rip both say so and explain how to fix it

## Options
- [ ] `--audio-langs eng --sub-langs eng` keeps only those tracks (plus untagged ones)
- [ ] `--compress` produces `<name> - x265.mkv` (HandBrakeCLI and, with `compress.encoder = "ffmpeg"`, ffmpeg)
- [ ] `--compress --delete-source` leaves only the compressed file, under the library name
- [ ] `--no-eject`, `--dry-run`, `--overwrite` behave as documented
