#!/usr/bin/env bash
# Run bdrip from its Docker image, passing in the drive and the output folder.
# Each run starts a fresh container that fetches the current MakeMKV beta key.
#
# Usage: scripts/docker-bdrip.sh <bdrip arguments>
#   scripts/docker-bdrip.sh doctor
#   scripts/docker-bdrip.sh scan
#   scripts/docker-bdrip.sh rip --name "Example Movie (2010)"
#
# Environment:
#   BDRIP_DEVICE  drive (default /dev/sr0)
#   BDRIP_OUTPUT  library folder on this machine (default ~/Videos/Movies)
#   BDRIP_IMAGE   image name (default bdrip; build it with
#                 docker build -f docker/Dockerfile -t bdrip .)
#   MAKEMKV_KEY   BETA (default), a key of your own, or NONE
set -euo pipefail

die() { echo "error: $*" >&2; exit 1; }

device="${BDRIP_DEVICE:-/dev/sr0}"
output="${BDRIP_OUTPUT:-$HOME/Videos/Movies}"
image="${BDRIP_IMAGE:-bdrip}"

command -v docker >/dev/null || die "docker is not installed"
[ -b "$device" ] || die "no drive at $device (is it plugged in? set BDRIP_DEVICE for another drive)"

# MakeMKV talks to the drive through its SCSI generic device (/dev/sgN).
name="$(basename "$(readlink -f "$device")")"
sg="$(ls "/sys/class/block/$name/device/scsi_generic" 2>/dev/null | head -1 || true)"
[ -n "$sg" ] || die "no SCSI generic device for $device; load the sg module: sudo modprobe sg"
sg="/dev/$sg"

mkdir -p "$output"

args=(--rm
      --device "$device" --device "$sg"
      --user "$(id -u):$(id -g)"
      -v "$(readlink -f "$output"):/output"
      -e BDRIP_DEVICE="$device"
      -e MAKEMKV_KEY="${MAKEMKV_KEY:-BETA}")
# Give the container the groups that own the drive's device files (usually cdrom).
for gid in $(stat -c %g "$device" "$sg" | sort -u); do
    args+=(--group-add "$gid")
done
if [ -t 0 ] && [ -t 1 ]; then
    args+=(-it)
fi

exec docker run "${args[@]}" "$image" "$@"
