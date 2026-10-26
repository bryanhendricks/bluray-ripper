#!/usr/bin/env bash
# Download, verify, build and install MakeMKV (makemkvcon only, no GUI) from
# makemkv.com, following the upstream Linux instructions:
# https://forum.makemkv.com/forum/viewtopic.php?f=3&t=224
#
# Running it accepts MakeMKV's licence (src/eula_en_linux.txt in makemkv-bin)
# on your behalf, without MakeMKV's interactive prompt.
# This script does not register MakeMKV; see docker/makemkv_beta_key.py.
#
# Usage: scripts/install-makemkv.sh [--version X.Y.Z] [--prefix /usr] [--destdir DIR]
#                                   [--build-dir DIR] [--no-deps] [--download-only]
#   --destdir DIR  install under DIR (staged, e.g. for a Docker build) instead of /
set -euo pipefail

BASE_URL=https://www.makemkv.com/download
version=""
prefix=/usr
destdir=""
build_dir="${XDG_CACHE_HOME:-$HOME/.cache}/bdrip/makemkv-build"
install_deps=1
download_only=0

die() { echo "error: $*" >&2; exit 1; }
step() { echo; echo "==> $*"; }

while [ $# -gt 0 ]; do
    case "$1" in
        --version) version="${2:?--version needs a value}"; shift 2 ;;
        --prefix) prefix="${2:?--prefix needs a value}"; shift 2 ;;
        --destdir) destdir="${2:?--destdir needs a value}"; shift 2 ;;
        --build-dir) build_dir="${2:?--build-dir needs a value}"; shift 2 ;;
        --no-deps) install_deps=0; shift ;;
        --download-only) download_only=1; shift ;;
        -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown option: $1" ;;
    esac
done

# Root (e.g. in a Docker build) needs no sudo.
if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO=sudo; fi

command -v curl >/dev/null || die "curl is required"
command -v sha256sum >/dev/null || die "sha256sum is required"

if [ -z "$version" ]; then
    step "Finding the latest MakeMKV version"
    # The download page links the signed checksum list for the current release.
    version=$(curl -fsSL "$BASE_URL/" | grep -oE 'makemkv-sha-[0-9]+(\.[0-9]+)+\.txt' \
              | sed -E 's/makemkv-sha-(.*)\.txt/\1/' | sort -V | tail -1)
    [ -n "$version" ] || die "could not find a version on $BASE_URL/ (pass --version)"
fi
echo "MakeMKV $version"

oss="makemkv-oss-$version"
bin="makemkv-bin-$version"
work="$build_dir/$version"
mkdir -p "$work"
cd "$work"

step "Downloading into $work"
curl -fsSL -o "makemkv-sha-$version.txt" "$BASE_URL/makemkv-sha-$version.txt"
for f in "$oss.tar.gz" "$bin.tar.gz"; do
    if [ ! -f "$f" ]; then
        curl -fL --progress-bar -o "$f.part" "$BASE_URL/$f" || die "download of $f failed"
        mv -f "$f.part" "$f"
    fi
done

step "Checking SHA-256 checksums"
# Only the two Linux tarballs; the list also covers the Windows and macOS files.
grep -E "  ($oss|$bin)\.tar\.gz\$" "makemkv-sha-$version.txt" > linux.sha256
[ "$(wc -l < linux.sha256)" -eq 2 ] || die "checksum list has no entries for $version"
if ! sha256sum -c linux.sha256; then
    rm -f "$oss.tar.gz" "$bin.tar.gz"
    die "checksum mismatch; the downloads were deleted, run the script again"
fi

rm -rf "$oss" "$bin"
tar xzf "$oss.tar.gz"
tar xzf "$bin.tar.gz"

if [ "$download_only" -eq 1 ]; then
    echo; echo "Downloaded and verified in $work"
    exit 0
fi

if [ "$install_deps" -eq 1 ]; then
    step "Installing build dependencies${SUDO:+ (needs sudo)}"
    if command -v apt-get >/dev/null; then
        $SUDO apt-get update
        $SUDO apt-get install -y --no-install-recommends build-essential pkg-config libc6-dev \
            libssl-dev libexpat1-dev libavcodec-dev zlib1g-dev
    elif command -v dnf >/dev/null; then
        # pkgconfig() names let dnf pick ffmpeg-free or RPM Fusion's ffmpeg,
        # whichever is installed.
        $SUDO dnf install -y gcc-c++ make pkgconf-pkg-config glibc-devel \
            'pkgconfig(openssl)' 'pkgconfig(expat)' 'pkgconfig(zlib)' 'pkgconfig(libavcodec)'
    else
        die "unknown package manager; install the build tools yourself and use --no-deps"
    fi
fi

jobs=$(nproc 2>/dev/null || echo 2)

step "Building $oss"
(cd "$oss" && ./configure --prefix="$prefix" --disable-gui && make -j"$jobs")

step "MakeMKV licence"
# makemkv-bin's Makefile skips its prompt when this marker exists.
mkdir -p "$bin/tmp"
echo accepted > "$bin/tmp/eula_accepted"
echo "Accepted on your behalf. The licence text is in $work/$bin/src/eula_en_linux.txt"
(cd "$bin" && make)

# A staged install into a directory you own needs no sudo either.
if [ -n "$destdir" ]; then
    mkdir -p "$destdir"
    [ -w "$destdir" ] && SUDO=""
fi
step "Installing into ${destdir}${prefix}${SUDO:+ (needs sudo)}"
(cd "$oss" && $SUDO make install DESTDIR="$destdir")
(cd "$bin" && $SUDO make install DESTDIR="$destdir" PREFIX="$prefix")

if [ -n "$destdir" ]; then
    echo; echo "MakeMKV $version is staged in $destdir (run ldconfig after copying it into place)."
    exit 0
fi

step "Checking makemkvcon"
command -v makemkvcon >/dev/null || die "makemkvcon is not on PATH (is $prefix/bin in PATH?)"
makemkvcon -r --cache=1 info disc:9999 | grep -E '^MSG:(1005|5021|5052|5053|5054|5055|5095),' || true

cat <<EOF

MakeMKV $version is installed. Next:
  - Run 'bdrip doctor' to check the drive, permissions and backends.
  - MakeMKV runs in its evaluation mode until it has a key in
    ~/.MakeMKV/settings.conf (app_Key = "..."). To fetch and set the current
    free beta key: python3 docker/makemkv_beta_key.py
EOF
