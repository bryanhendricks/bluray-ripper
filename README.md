# bdrip

A Linux command-line tool that rips the main feature, or titles you pick, from a
**1080p Blu-ray** in a USB drive into MKV files laid out for Plex and Jellyfin.

bdrip runs existing tools and does no decryption of its own:

| Backend | Uses | Notes |
|---|---|---|
| `libbluray` | `bd_info`, `bd_list_titles`, `ffmpeg -i bluray:` | Open source. Reads only discs that libaacs/libbdplus on your system can open. |
| `makemkv` | `makemkvcon` | Proprietary (free beta key or paid licence), set up by you in MakeMKV. |

With `--backend auto` (the default), bdrip uses MakeMKV if it is installed and
registered, and libbluray otherwise. If a disc won't open with one backend,
bdrip offers to try the other.

4K UHD, DVDs, AACS 2.x and LibreDrive are out of scope.

> **Legal note.** Circumventing disc copy protection may be illegal where you
> live (for example under the US DMCA), even for personal backups. You are
> responsible for complying with your local law. bdrip does not include,
> download or point to any key material (AACS keys, host certificates, VUK
> databases). bdrip itself does not manage MakeMKV registration keys; the
> optional Docker image fetches MakeMKV's publicly posted beta key.

## Install

You need Python 3.10 or newer, at least one backend, and optionally HandBrakeCLI
for `--compress`.

### Debian / Ubuntu

```sh
sudo apt install pipx ffmpeg libbluray-bin libaacs0 libbdplus0 eject
sudo apt install handbrake-cli        # optional, for --compress
```

On Ubuntu, `libaacs0`, `libbdplus0` and `handbrake-cli` are in the *universe* component.

### Fedora

Fedora's own `ffmpeg-free` lacks some features, and libaacs is not in the main
repositories. Enable [RPM Fusion](https://rpmfusion.org/Configuration) (free) first, then:

```sh
sudo dnf install pipx libbluray-utils libaacs libbdplus util-linux
sudo dnf install ffmpeg --allowerasing   # RPM Fusion ffmpeg replaces ffmpeg-free
sudo dnf install HandBrake-cli           # optional, for --compress (RPM Fusion)
```

Package names change between releases. If one isn't found, try `dnf search libbluray` and similar.

### MakeMKV (optional)

bdrip needs the `makemkvcon` program on your `PATH`. To build it from
makemkv.com the way the upstream Linux instructions describe, run:

```sh
scripts/install-makemkv.sh            # latest version; --version X.Y.Z to pin one
```

The script:

1. Finds the current version on makemkv.com.
2. Downloads the `makemkv-oss` and `makemkv-bin` tarballs and checks them
   against MakeMKV's published SHA-256 list. It doesn't check the list's PGP
   signature.
3. Installs the build dependencies with apt or dnf.
4. Builds without the GUI and installs into `/usr`, using sudo for both steps.

**Running the script accepts MakeMKV's licence on your behalf**, skipping
MakeMKV's own prompt, so read the licence first. Its text is in
`src/eula_en_linux.txt` inside the build folder the script prints, and
`--download-only` fetches it without installing anything. The script doesn't
register MakeMKV: enter a key in its GUI, or as `app_Key` in
`~/.MakeMKV/settings.conf`, when you need one. bdrip only reports when the
evaluation or key has expired.

MakeMKV beta builds stop working a while after their release. To update, run
the script again.

### Docker (MakeMKV included)

The image in `docker/` bundles bdrip, MakeMKV (built from makemkv.com when the
image is built), ffmpeg and the libbluray tools. Each container starts with
fresh state. On every start it fetches the current free beta key from
[MakeMKV's forum](https://forum.makemkv.com/forum/viewtopic.php?f=5&t=1053),
so there's nothing to register:

```sh
docker build -f docker/Dockerfile -t bdrip .          # add --build-arg MAKEMKV_VERSION=X.Y.Z to pin
scripts/docker-bdrip.sh doctor
scripts/docker-bdrip.sh scan
scripts/docker-bdrip.sh rip --name "Example Movie (2010)"
```

`scripts/docker-bdrip.sh` passes in the drive (`/dev/sr0`, or `BDRIP_DEVICE`)
and its `/dev/sgN`, mounts `~/Videos/Movies` (or `BDRIP_OUTPUT`) at `/output`,
and runs as your user with the drive's group. Then it runs bdrip with your
arguments.

Set `MAKEMKV_KEY` to use your own key, or to `NONE` to write no key.

- **Expired beta key:** if the posted key has expired and no new one is up
  yet, MakeMKV refuses to rip until it is. That can take a few days.
- **Expired MakeMKV release:** rebuild the image (`docker build --pull ...`)
  to get the latest version.
- **`bdrip compress`:** inside the container, paths refer to `/output`, for
  example `scripts/docker-bdrip.sh compress "/output/Movie (2010)/Movie (2010).mkv"`.

The beta key is fetched by `docker/makemkv_beta_key.py`. Its approach follows
[jlesage/docker-makemkv](https://github.com/jlesage/docker-makemkv) (MIT), but
it only accepts text that looks like a key, so a changed page can't put
anything else into MakeMKV's settings.

### bdrip itself

```sh
git clone https://github.com/bryanhendricks/bluray-ripper.git && cd bluray-ripper
pipx install .
bdrip doctor
```

## Drive permissions (one-time setup)

MakeMKV, and drive authentication generally, talk to the drive through the SCSI
generic driver `sg`:

```sh
sudo modprobe sg
echo sg | sudo tee /etc/modules-load.d/sg.conf     # load it at every boot
```

Your user needs read/write access to `/dev/sr0` and the matching `/dev/sgN`.
These devices usually belong to the `cdrom` group (`optical` on Arch-based
systems):

```sh
sudo usermod -aG cdrom "$USER"    # then log out and back in
```

`bdrip doctor` checks all of this and prints the exact commands for your system.

## Usage

```sh
bdrip doctor                                 # check drive, permissions, tools
bdrip scan                                   # list titles, mark the main feature
bdrip scan --streams                         # include audio/subtitle tracks
bdrip rip --name "Example Movie (2010)"      # rip the main feature
bdrip rip --titles 3 --name "Example Movie (2010)"
bdrip rip --titles 00800.mpls                # pick by playlist file
bdrip rip --all --min-length 20m --tv --season 1 --name "Some Show"
bdrip rip --audio-langs eng,ger --sub-langs eng
bdrip rip --compress                         # also make an x265 copy
bdrip compress "~/Videos/Movies/Example Movie (2010)/Example Movie (2010).mkv"
bdrip rip --dry-run                          # show the plan, rip nothing
```

Output goes to `~/Videos/Movies/<Title> (<Year>)/<Title> (<Year>).mkv`. TV
discs ripped with `--tv` become `<Show>/Season NN/<Show> - SNNEMM.mkv`. Without
`--name`, bdrip suggests a name from the disc and asks for it, or uses the
suggestion when not run from a terminal.

**Main feature detection.** bdrip picks the longest title and ignores
playlists that are exact duplicates of it. It flags the choice as ambiguous
when several distinct playlists have nearly the same length. That happens with
decoy playlists, alternate cuts and per-language versions. When the choice is
ambiguous, bdrip asks you to choose. In scripts, pass `--titles N`, or `--yes`
to accept its best guess.

**`--all`** rips every distinct title at least `--min-length` long. It skips
duplicates and "play all" playlists made from the episode clips.

**While ripping**, bdrip:

1. Checks free space against the estimated size before it starts.
2. Rips into a hidden temporary folder next to the destination. Ctrl-C or a failure removes that folder.
3. Retries after a read error (`read_retries`, default 1 extra attempt).
4. Uses ffprobe to check the result. The duration must be within 5 s or 1 % of the title's length, and video and audio must be present. A file that fails is kept as `*.unverified.mkv` so you can inspect it.
5. Ejects the disc (unless you pass `--no-eject`). Any compression runs after the eject, so you can insert the next disc.

**Compression** (`--compress`, or `compress_by_default = true`) uses
HandBrakeCLI if it is installed and ffmpeg otherwise. The default settings are
x265 10-bit at RF/CRF 21 with preset slow. All audio is passed through, an AAC
stereo track is added for compatibility, and subtitles are passed through into
MKV. The compressed file is written next to the remux as
`<name> - x265.mkv`. With `--delete-source`, the remux is deleted and the
compressed file takes its name.

## Configuration

`bdrip config --init` writes `~/.config/bdrip/config.toml` with every setting
and its default. `bdrip config` shows the settings in effect. The main ones:

```toml
backend = "auto"              # auto | libbluray | makemkv
device = "/dev/sr0"
output_dir = "~/Videos/Movies"
min_length = "20m"
movie_template = "{name}/{name}"
tv_template = "{title}/Season {season:02d}/{title} - S{season:02d}E{episode:02d}"
fallback = "ask"              # ask | always | never

[compress]
encoder = "auto"              # auto | handbrake | ffmpeg
video_codec = "x265_10bit"
quality = 21
preset = "slow"
```

## Troubleshooting

| Message | What to do |
|---|---|
| `No optical drive at /dev/sr0` | Check the USB cable and port (many drives need a powered port), and look at `dmesg \| tail`. Use `--device` if the drive is `/dev/sr1`. |
| `Permission denied opening /dev/sr0` / no access to `/dev/sgN` | See [Drive permissions](#drive-permissions-one-time-setup). Log out and back in after changing groups. |
| `This disc isn't readable with the open-source stack` | libaacs can't decrypt this disc. Try `--backend makemkv`. |
| `MakeMKV refuses to run: ... evaluation period has expired` | Enter a current key in MakeMKV (Help → Register) or update MakeMKV. |
| `Read error ... at about 1:02:03` | Clean the disc (wipe straight from the centre outwards) and retry. MakeMKV is often more patient with damaged discs. |
| `Not enough free space` | Free space, or pick another `--output-dir`. Remuxes of a feature film are typically 20–40 GB. |
| `Output verification failed` | The file is kept as `*.unverified.mkv`. A short file usually means a read error. If the file plays fine, use `--no-verify`. |
| `main feature is ambiguous` | Look at `bdrip scan` and choose with `--titles`. On decoy discs, check the correct playlist in an online disc database. |

Known limitations of the **libbluray** backend:
- ffmpeg's `bluray:` input carries no chapter marks and often no language tags.
  Tracks without a language tag are kept by `--audio-langs`/`--sub-langs`.
- Sizes shown by `scan` are estimates (`~`), based on `size_estimate_mbps`.
- `bd_list_titles` (libbluray 1.4) doesn't print which clips each playlist is
  made of. bdrip therefore relies on libbluray to drop duplicate playlists, and
  recognises "play all" playlists by their clip count and total length. Decoy
  playlists of the same length are flagged as ambiguous, not resolved.

With the **MakeMKV** backend, MakeMKV's own *default selection rule* decides
which tracks are kept. To keep everything, set the rule to `+sel:all` in
MakeMKV's preferences. If a rip has fewer tracks than the disc lists, bdrip
warns you.

Exit codes: 0 ok, 2 bad usage/config/selection, 3 no drive or disc,
4 permissions, 5 decryption, 6 MakeMKV key, 7 read error, 8 disk space,
9 verification, 10 missing tools/backend, 130 interrupted.

## Development

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e '.[test]'
pytest
```

The tests need no drive. Parsers are tested against captured text in
`tests/fixtures/`, and the rip flows run against faked external programs (see
`tests/test_integration.py`). To capture fixtures from a real disc:

```sh
bdrip scan --dump-raw ./capture
```

[docs/manual-test-checklist.md](docs/manual-test-checklist.md) lists the checks to run on real discs.
To test from a Windows machine through WSL2, see [docs/wsl-testing.md](docs/wsl-testing.md).
