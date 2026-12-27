# bdrip

A Linux command-line tool that rips the main feature, or titles you pick, from a
**1080p Blu-ray** in a USB drive into MKV files laid out for Plex and Jellyfin.

bdrip runs existing tools and does no decryption of its own:

| Backend | Uses | Notes |
|---|---|---|
| `libbluray` | `bd_info`, `bd_list_titles`, `ffmpeg -i bluray:` | Open source. Reads only discs that libaacs/libbdplus on your system can open. |
| `makemkv` | `makemkvcon` | Proprietary, with a free beta key or a paid licence. Opens most commercial discs. |

With `--backend auto` (the default), bdrip uses MakeMKV if it is installed and
registered, and libbluray otherwise. If a disc won't open with one backend,
bdrip offers to try the other.

4K UHD discs and DVDs are not supported.

**What's been tested:** ripping a full film with MakeMKV in the Docker image, on
one drive and one disc (*Iron Man*), on Ubuntu. Ripping with the `libbluray`
backend, `--compress`, TV discs and Fedora have only been tested with simulated
tools, not real discs.

> **Legal note.** Circumventing disc copy protection may be illegal where you
> live (for example under the US DMCA), even for personal backups. You are
> responsible for complying with your local law. bdrip does not include,
> download or point to any key material (AACS keys, host certificates, VUK
> databases). The Docker image, and an optional script, fetch the free beta key
> that MakeMKV's developer posts publicly.

## Quick start (Docker, on Ubuntu)

This is the easiest way. The Docker image includes everything, MakeMKV too, and
there's nothing to register. You need a Linux PC, a USB Blu-ray drive and about
50 GB of free space per film.

**One-time setup:**

1. Install Git and Docker, and let your user run Docker:

   ```sh
   sudo apt install git docker.io docker-buildx
   sudo usermod -aG docker "$USER"
   ```

   Then log out and back in.

2. Load the `sg` driver, which MakeMKV needs to talk to the drive, now and at
   every boot:

   ```sh
   sudo modprobe sg
   echo sg | sudo tee /etc/modules-load.d/sg.conf
   ```

3. Download this project and build the image, which takes a few minutes:

   ```sh
   git clone https://github.com/bryanhendricks/bluray-ripper.git
   cd bluray-ripper
   docker build -f docker/Dockerfile -t bdrip .
   ```

   Building the image accepts MakeMKV's licence on your behalf. See
   [MakeMKV](#makemkv) for how to read it first.

**For each disc**, put it in the drive, open a terminal in the `bluray-ripper`
folder and run:

```sh
scripts/docker-bdrip.sh doctor                           # check that everything is ready
scripts/docker-bdrip.sh rip --name "Iron Man (2008)"     # rip the film
```

Use the film's own title and year, so that Plex or Jellyfin recognises it. The
film is saved as `~/Videos/Movies/Iron Man (2008)/Iron Man (2008).mkv`, and the
disc ejects when it's done. Allow an hour or more per film, and don't let the PC
go to sleep meanwhile.

In the `doctor` output, only `[FAIL]` and `[WARN]` lines need attention. The
`[info]` lines about HandBrakeCLI and `KEYDB.cfg` are normal.

If bdrip can't tell which title is the film, it asks you. To see what's on a
disc first, run `scripts/docker-bdrip.sh scan`.

Ready-made commands for specific box sets are in [disc-scripts](disc-scripts/README.md).

**If MakeMKV says it's too old or has expired**, get the latest version.
`--no-cache` matters: without it, Docker may reuse the old one.

```sh
git pull
docker build --no-cache --pull -f docker/Dockerfile -t bdrip .
```

If something else goes wrong, see [Troubleshooting](#troubleshooting).

## More about the Docker image

`scripts/docker-bdrip.sh` takes the same arguments as the `bdrip` command
described under [Usage](#usage). It passes in the drive and its `/dev/sgN`
device, and runs as your user, so the files belong to you. These environment
variables change what it does:

| Variable | Default | Meaning |
|---|---|---|
| `BDRIP_OUTPUT` | `~/Videos/Movies` | folder to save into |
| `BDRIP_DEVICE` | `/dev/sr0` | the Blu-ray drive |
| `MAKEMKV_KEY` | `BETA` | `BETA` fetches the current beta key, `NONE` uses no key, or give your own key |
| `BDRIP_IMAGE` | `bdrip` | name of the Docker image |

For example: `BDRIP_OUTPUT=/mnt/media/Movies scripts/docker-bdrip.sh rip --name "Iron Man (2008)"`

- **Fresh every time.** Each run starts a new container and keeps nothing but
  the ripped files. There's no config file to edit, so use command-line options.
- **The beta key** is free while MakeMKV is in beta. Each start fetches the
  current one from
  [MakeMKV's forum](https://forum.makemkv.com/forum/viewtopic.php?f=5&t=1053),
  so you need an internet connection. If the posted key has expired, MakeMKV
  may not work until a new one is posted, which can take a few days.
- **Paths** inside the container start at `/output`, which is your output
  folder. This matters for `compress`, for example
  `scripts/docker-bdrip.sh compress "/output/Iron Man (2008)/Iron Man (2008).mkv"`.
- **Pinning a MakeMKV version:** add `--build-arg MAKEMKV_VERSION=X.Y.Z` to
  `docker build`.

`docker/makemkv_beta_key.py` fetches the key. Its approach follows
[jlesage/docker-makemkv](https://github.com/jlesage/docker-makemkv) (MIT), but
it only accepts text that looks like a key, so a changed page can't put
anything else into MakeMKV's settings.

## Install without Docker

You need Python 3.10 or newer, at least one backend, and optionally HandBrakeCLI
for `--compress`.

### 1. Tools

**Debian / Ubuntu:**

```sh
sudo apt install git pipx ffmpeg libbluray-bin libaacs0 libbdplus0 eject
sudo apt install handbrake-cli        # optional, for --compress
```

On Ubuntu, `libaacs0`, `libbdplus0` and `handbrake-cli` are in the *universe* component.

**Fedora:** Fedora's own `ffmpeg-free` lacks some features, and libaacs is not
in the main repositories. Enable [RPM Fusion](https://rpmfusion.org/Configuration)
(free) first, then:

```sh
sudo dnf install git pipx libbluray-utils libaacs libbdplus util-linux
sudo dnf install ffmpeg --allowerasing   # RPM Fusion ffmpeg replaces ffmpeg-free
sudo dnf install HandBrake-cli           # optional, for --compress (RPM Fusion)
```

Package names change between releases. If one isn't found, try `dnf search libbluray` and similar.

### 2. bdrip

```sh
git clone https://github.com/bryanhendricks/bluray-ripper.git
cd bluray-ripper
pipx install .
```

If `bdrip` isn't found afterwards, run `pipx ensurepath` and open a new terminal.

### 3. MakeMKV

Most commercial discs need MakeMKV. This script builds it from makemkv.com,
following MakeMKV's own Linux instructions:

```sh
scripts/install-makemkv.sh            # latest version; --version X.Y.Z to pin one
python3 docker/makemkv_beta_key.py    # optional: fetch and set the free beta key
```

Without a key, MakeMKV runs as a 30-day evaluation. If you have your own key,
add it with `python3 docker/makemkv_beta_key.py --key YOUR-KEY`.

MakeMKV releases stop working a while after they come out, and beta keys expire
every month or two. When that happens, run the same two commands again.

## MakeMKV

The install script, which the Docker build also uses:

1. Finds the current version on makemkv.com.
2. Downloads the `makemkv-oss` and `makemkv-bin` tarballs and checks them
   against MakeMKV's published SHA-256 list. It doesn't check the list's PGP
   signature.
3. Installs the build dependencies with apt or dnf.
4. Builds MakeMKV without its GUI and installs it into `/usr`.

**Running it accepts MakeMKV's licence on your behalf**, skipping MakeMKV's own
prompt. To read the licence first, run `scripts/install-makemkv.sh --download-only`,
which installs nothing, and open `makemkv-bin-<version>/src/eula_en_linux.txt`
in the folder it prints.

## Drive permissions (without Docker, one-time setup)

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

With Docker, replace `bdrip` with `scripts/docker-bdrip.sh` in these commands.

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
bdrip compress ~/Videos/Movies/"Example Movie (2010)/Example Movie (2010).mkv"
bdrip rip --dry-run                          # show the plan, rip nothing
```

Output goes to `~/Videos/Movies/<Title> (<Year>)/<Title> (<Year>).mkv`. TV
discs ripped with `--tv` become `<Show>/Season NN/<Show> - SNNEMM.mkv`. Without
`--name`, bdrip suggests a name from the disc and asks for it, or uses the
suggestion when not run from a terminal.

**Main feature detection.** bdrip picks the longest title, ignoring
menu loops and exact duplicates. It flags the choice as ambiguous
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
4. Uses ffprobe to check the result. The duration must be within 5 s or 1 % of the title's length, and video and audio must be present. If only an audio or subtitle track overruns, that's a warning, not a failure. A file that fails is kept as `*.unverified.mkv` so you can inspect it.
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
| `Permission denied opening /dev/sr0` / no access to `/dev/sgN` | See [Drive permissions](#drive-permissions-without-docker-one-time-setup). Log out and back in after changing groups. |
| `This disc isn't readable with the open-source stack` | libaacs can't decrypt this disc. Try `--backend makemkv`. |
| `MakeMKV refuses to run: ...` | The key or the MakeMKV release has expired. Docker: run it again to fetch a new key. If that doesn't help, rebuild with `--no-cache` (see [Quick start](#quick-start-docker-on-ubuntu)). Without Docker: repeat [step 3](#3-makemkv). |
| `no SCSI generic device for /dev/sr0` | Run `sudo modprobe sg`. |
| `permission denied` while connecting to Docker | Run `sudo usermod -aG docker "$USER"`, then log out and back in. |
| The drive keeps disconnecting | Try another USB port or cable, or a powered hub. On the test drive, changing the cable and port stopped it. |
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
which tracks are kept. In the tests it kept every audio and subtitle track. If
a rip has fewer tracks than the disc lists, bdrip warns you. To change the rule
without Docker, set `app_DefaultSelectionString = "+sel:all"` (keep everything)
in `~/.MakeMKV/settings.conf`. Some subtitle tracks may be "forced only" copies,
which show just the lines meant for viewers who don't use subtitles.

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

## Licence

[MIT](LICENSE). This covers bdrip's own code. MakeMKV, ffmpeg and the other tools
have their own licences. MakeMKV's program is proprietary, so share this
repository rather than a built Docker image.
