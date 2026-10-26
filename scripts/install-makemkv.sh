#!/usr/bin/env bash
# Download, verify, build and install MakeMKV (makemkvcon only, no GUI) from
# makemkv.com, following the upstream Linux instructions:
# https://forum.makemkv.com/forum/viewtopic.php?f=3&t=224
#
# The MakeMKV licence prompt is MakeMKV's own: you read it and type "yes".
# Once you have read it, --accept-eula answers it for you on later runs.
# This script does not register MakeMKV or handle any keys.
#
# Usage: scripts/install-makemkv.sh [--version X.Y.Z] [--prefix /usr]
#                                   [--build-dir DIR] [--no-deps] [--download-only]
#                                   [--accept-eula]
set -euo pipefail

BASE_URL=https://www.makemkv.com/download
version=""
prefix=/usr
build_dir="${XDG_CACHE_HOME:-$HOME/.cache}/bdrip/makemkv-build"
install_deps=1
download_only=0
accept_eula=0

die() { echo "error: $*" >&2; exit 1; }
step() { echo; echo "==> $*"; }

while [ $# -gt 0 ]; do
    case "$1" in
        --version) version="${2:?--version needs a value}"; shift 2 ;;
        --prefix) prefix="${2:?--prefix needs a value}"; shift 2 ;;
        --build-dir) build_dir="${2:?--build-dir needs a value}"; shift 2 ;;
        --no-deps) install_deps=0; shift ;;
        --download-only) download_only=1; shift ;;
        --accept-eula) accept_eula=1; shift ;;
        -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown option: $1" ;;
    esac
done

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

if [ "$accept_eula" -eq 0 ] && [ ! -t 0 ]; then
    die "run this from a terminal (MakeMKV's licence prompt needs your answer), or pass --accept-eula"
fi

if [ "$install_deps" -eq 1 ]; then
    step "Installing build dependencies (needs sudo)"
    if command -v apt-get >/dev/null; then
        sudo apt-get update
        sudo apt-get install -y build-essential pkg-config libc6-dev libssl-dev \
            libexpat1-dev libavcodec-dev zlib1g-dev less
    elif command -v dnf >/dev/null; then
        # pkgconfig() names let dnf pick ffmpeg-free or RPM Fusion's ffmpeg,
        # whichever is installed.
        sudo dnf install -y gcc-c++ make pkgconf-pkg-config glibc-devel less \
            'pkgconfig(openssl)' 'pkgconfig(expat)' 'pkgconfig(zlib)' 'pkgconfig(libavcodec)'
    else
        die "unknown package manager; install the build tools yourself and use --no-deps"
    fi
fi

jobs=$(nproc 2>/dev/null || echo 2)

step "Building $oss"
(cd "$oss" && ./configure --prefix="$prefix" --disable-gui && make -j"$jobs")

step "MakeMKV licence"
if [ "$accept_eula" -eq 1 ]; then
    # makemkv-bin's Makefile skips its prompt when this marker exists.
    mkdir -p "$bin/tmp"
    echo accepted > "$bin/tmp/eula_accepted"
    echo "Accepted with --accept-eula. The licence text is in $work/$bin/src/eula_en_linux.txt"
else
    echo "MakeMKV's licence opens in 'less' next (press q when done), then asks you to type \"yes\"."
fi
(cd "$bin" && make)

step "Installing into $prefix (needs sudo)"
(cd "$oss" && sudo make install)
(cd "$bin" && sudo make install PREFIX="$prefix")

step "Checking makemkvcon"
command -v makemkvcon >/dev/null || die "makemkvcon is not on PATH (is $prefix/bin in PATH?)"
makemkvcon -r --cache=1 info disc:9999 | grep -E '^MSG:(1005|5021|5052|5053|5054|5055|5095),' || true

cat <<EOF

MakeMKV $version is installed. Next:
  - Run 'bdrip doctor' to check the drive, permissions and backends.
  - Registration is up to you: MakeMKV runs in its evaluation mode until you
    enter a key in ~/.MakeMKV/settings.conf (app_Key = "...") or in the GUI.
    See makemkv.com for the current terms.
EOF
