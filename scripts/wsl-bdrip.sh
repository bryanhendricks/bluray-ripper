#!/bin/bash
# Usage: scripts/wsl-bdrip.sh <bdrip args...>
# Runs bdrip under WSL2 with a usbipd-attached drive warmed up and kept spinning.
# Some USB drives reset when they spin up from idle, which drops the USB/IP
# connection; see docs/wsl-testing.md.
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
cd /tmp
wait_sr0() { for i in $(seq 1 60); do [ -b /dev/sr0 ] && return 0; sleep 1; done; return 1; }
resets_before=$(dmesg | grep -c "USB disconnect")
for attempt in $(seq 1 6); do
  wait_sr0 || { echo "no /dev/sr0"; exit 1; }
  dd if=/dev/sr0 of=/dev/null bs=2048 skip=16 count=1 iflag=direct status=none 2>/dev/null && break
  echo "(warm-up attempt $attempt failed; waiting for re-attach)"; sleep 8
done
( while true; do dd if=/dev/sr0 of=/dev/null bs=2048 count=1 skip=$((RANDOM * 50)) iflag=direct status=none 2>/dev/null; sleep 10; done ) &
KA=$!; trap 'kill $KA 2>/dev/null' EXIT
sleep 1
bdrip "$@"; rc=$?
echo "[bdrip exit code: $rc; USB resets during run: $(( $(dmesg | grep -c 'USB disconnect') - resets_before ))]"
