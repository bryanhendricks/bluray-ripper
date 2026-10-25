"""Optical drive discovery, disc presence and eject (Linux)."""

from __future__ import annotations

import errno
import glob
import os
from pathlib import Path

from . import proc
from .errors import DevicePermissionError, NoDiscError, NoDriveError

# linux/cdrom.h
CDROM_DRIVE_STATUS = 0x5326
CDSL_CURRENT = 0x7FFFFFFF
CDS_NO_INFO, CDS_NO_DISC, CDS_TRAY_OPEN, CDS_DRIVE_NOT_READY, CDS_DISC_OK = range(5)

STATUS_NAMES = {
    CDS_NO_INFO: "unknown",
    CDS_NO_DISC: "no_disc",
    CDS_TRAY_OPEN: "tray_open",
    CDS_DRIVE_NOT_READY: "not_ready",
    CDS_DISC_OK: "disc_ok",
}


def optical_devices() -> list[str]:
    return sorted(glob.glob("/dev/sr[0-9]*"))


def sg_devices() -> list[str]:
    return sorted(glob.glob("/dev/sg[0-9]*"))


def sg_for(device: str) -> str | None:
    """The /dev/sgN node belonging to /dev/srN, via sysfs."""
    name = os.path.basename(os.path.realpath(device))
    entries = glob.glob(f"/sys/block/{name}/device/scsi_generic/sg*")
    return f"/dev/{os.path.basename(entries[0])}" if entries else None


def sg_module_loaded() -> bool:
    # /sys/module/sg exists both for a loaded module and for a built-in driver.
    return Path("/sys/module/sg").exists()


def drive_model(device: str) -> str:
    name = os.path.basename(os.path.realpath(device))
    parts = []
    for attr in ("vendor", "model", "rev"):
        try:
            parts.append(Path(f"/sys/block/{name}/device/{attr}").read_text().strip())
        except OSError:
            pass
    return " ".join(p for p in parts if p)


def disc_status(device: str) -> str:
    """One of: disc_ok, no_disc, tray_open, not_ready, unknown.

    Raises NoDriveError / DevicePermissionError when the device can't be opened.
    """
    import fcntl  # Linux only; imported lazily so the package imports elsewhere

    try:
        fd = os.open(device, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError as exc:
        raise NoDriveError(f"{device} does not exist.", no_drive_hint()) from exc
    except PermissionError as exc:
        raise DevicePermissionError(f"Permission denied opening {device}.", permission_hint(device)) from exc
    try:
        status = fcntl.ioctl(fd, CDROM_DRIVE_STATUS, CDSL_CURRENT)
    except OSError as exc:
        if exc.errno in (errno.ENOTTY, errno.EINVAL):
            return "unknown"
        raise
    finally:
        os.close(fd)
    return STATUS_NAMES.get(status, "unknown")


def ensure_disc(device: str) -> None:
    """Raise a clear error unless ``device`` is a drive holding a disc."""
    if not os.path.exists(device):
        found = optical_devices()
        hint = f"Found: {', '.join(found)}. Use --device." if found else no_drive_hint()
        raise NoDriveError(f"No optical drive at {device}.", hint)
    status = disc_status(device)
    if status == "no_disc":
        raise NoDiscError(f"No disc in {device}.", "Insert a Blu-ray and wait for the drive to settle.")
    if status == "tray_open":
        raise NoDiscError(f"The tray of {device} is open.", "Close the tray and wait for the disc to spin up.")
    if status == "not_ready":
        raise NoDiscError(f"{device} is not ready yet.", "Wait a few seconds for the disc to spin up, then retry.")
    if not os.access(device, os.R_OK):
        raise DevicePermissionError(f"No read permission on {device}.", permission_hint(device))
    sg = sg_for(device)
    if sg and not os.access(sg, os.R_OK | os.W_OK):
        raise DevicePermissionError(f"No read/write permission on {sg} (needed for drive authentication).",
                                    permission_hint(sg))


def device_group(path: str) -> str | None:
    try:
        import grp

        return grp.getgrgid(os.stat(path).st_gid).gr_name
    except (ImportError, KeyError, OSError):
        return None


def permission_hint(path: str) -> str:
    group = device_group(path) or "cdrom"
    return (f"Add yourself to the '{group}' group: sudo usermod -aG {group} $USER  "
            f"(then log out and back in). On Arch-based systems the group is 'optical'.")


def no_drive_hint() -> str:
    return ("Plug in the USB Blu-ray drive and check 'dmesg | tail' for errors. "
            "If /dev/sr0 is missing but the drive shows up in 'lsusb', try another USB port or cable "
            "(many drives need a powered port).")


def eject(device: str) -> bool:
    if proc.which("eject") is None:
        return False
    try:
        return proc.run(["eject", device], timeout=60, check=False).returncode == 0
    except Exception:
        return False
