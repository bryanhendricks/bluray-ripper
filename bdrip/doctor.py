"""`bdrip doctor`: environment checks with actionable fixes."""

from __future__ import annotations

import ctypes.util
import os
from dataclasses import dataclass
from pathlib import Path

from . import drive, proc

OK, WARN, FAIL, INFO = "ok", "warn", "fail", "info"

# tool/library -> package name per distro family
PACKAGES = {
    "ffmpeg": {"debian": "ffmpeg", "fedora": "ffmpeg", "arch": "ffmpeg"},
    "bd_list_titles": {"debian": "libbluray-bin", "fedora": "libbluray-utils", "arch": "libbluray"},
    "libaacs": {"debian": "libaacs0", "fedora": "libaacs", "arch": "libaacs"},
    "libbdplus": {"debian": "libbdplus0", "fedora": "libbdplus", "arch": "libbdplus"},
    "HandBrakeCLI": {"debian": "handbrake-cli", "fedora": "HandBrake-cli", "arch": "handbrake-cli"},
    "eject": {"debian": "eject", "fedora": "util-linux", "arch": "util-linux"},
}
PACKAGES["bd_info"] = PACKAGES["bd_list_titles"]
PACKAGES["ffprobe"] = PACKAGES["ffmpeg"]
RPMFUSION = {"ffmpeg", "libaacs", "libbdplus", "HandBrake-cli"}


@dataclass
class Check:
    name: str
    status: str
    detail: str
    fix: str = ""


def distro_family(os_release: str | None = None) -> str | None:
    if os_release is None:
        try:
            os_release = Path("/etc/os-release").read_text()
        except OSError:
            return None
    values = {}
    for line in os_release.splitlines():
        key, _, val = line.partition("=")
        values[key.strip()] = val.strip().strip('"')
    ids = [values.get("ID", "")] + values.get("ID_LIKE", "").split()
    for family, members in (("debian", {"debian", "ubuntu"}), ("fedora", {"fedora", "rhel", "centos"}),
                            ("arch", {"arch"})):
        if members & set(ids):
            return family
    return None


def install_hint(tool: str, family: str | None) -> str:
    pkgs = PACKAGES.get(tool)
    if not pkgs:
        return ""
    if family == "debian":
        return f"sudo apt install {pkgs['debian']}"
    if family == "fedora":
        pkg = pkgs["fedora"]
        extra = " (from RPM Fusion: https://rpmfusion.org/Configuration)" if pkg in RPMFUSION else ""
        return f"sudo dnf install {pkg}{extra}"
    if family == "arch":
        return f"sudo pacman -S {pkgs['arch']}"
    return f"install {pkgs['debian']} (Debian/Ubuntu) or {pkgs['fedora']} (Fedora)"


def keydb_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "aacs" / "KEYDB.cfg"


def check_drives() -> list[Check]:
    checks = []
    srs = drive.optical_devices()
    if not srs:
        checks.append(Check("optical drive", FAIL, "no /dev/sr* device found", drive.no_drive_hint()))
    for dev in srs:
        model = drive.drive_model(dev)
        try:
            status = drive.disc_status(dev)
            checks.append(Check(f"drive {dev}", OK, f"{model or 'unknown model'}; disc status: {status}"))
        except drive.DevicePermissionError as exc:
            checks.append(Check(f"drive {dev}", FAIL, str(exc), exc.hint or ""))
        except (drive.NoDriveError, OSError) as exc:
            checks.append(Check(f"drive {dev}", FAIL, str(exc)))
        if not os.access(dev, os.R_OK):
            checks.append(Check(f"access {dev}", FAIL, "no read permission", drive.permission_hint(dev)))

    if drive.sg_module_loaded():
        checks.append(Check("sg kernel module", OK, "loaded"))
    else:
        checks.append(Check("sg kernel module", FAIL, "not loaded (MakeMKV and drive authentication need /dev/sg*)",
                            "sudo modprobe sg   and persist it with:  echo sg | sudo tee /etc/modules-load.d/sg.conf"))
    for dev in srs:
        sg = drive.sg_for(dev)
        if sg is None:
            if drive.sg_module_loaded():
                checks.append(Check(f"sg node for {dev}", WARN, "no matching /dev/sg* found in sysfs"))
            continue
        if os.access(sg, os.R_OK | os.W_OK):
            checks.append(Check(f"access {sg}", OK, f"read/write (belongs to {dev})"))
        else:
            checks.append(Check(f"access {sg}", FAIL, "no read/write permission", drive.permission_hint(sg)))
    return checks


def check_tools(family: str | None) -> list[Check]:
    checks = []
    versions = {
        "ffmpeg": ["ffmpeg", "-version"],
        "ffprobe": ["ffprobe", "-version"],
        "HandBrakeCLI": ["HandBrakeCLI", "--version"],
    }
    purpose = {
        "ffmpeg": "libbluray backend rips, track filtering, compression",
        "ffprobe": "output verification",
        "bd_info": "AACS status check before ripping (libbluray backend)",
        "bd_list_titles": "title enumeration (libbluray backend)",
        "HandBrakeCLI": "optional, --compress",
        "eject": "eject after rip",
    }
    for tool, why in purpose.items():
        path = proc.which(tool)
        if path is None:
            status = INFO if tool == "HandBrakeCLI" else WARN
            checks.append(Check(tool, status, f"not found ({why})", install_hint(tool, family)))
            continue
        version = proc.version_line(versions[tool]) if tool in versions else None
        checks.append(Check(tool, OK, version or path))
    return checks


def check_makemkv() -> list[Check]:
    from .backends.makemkv import MakeMKVBackend

    if proc.which("makemkvcon") is None:
        return [Check("makemkvcon", INFO, "not found (optional MakeMKV backend)",
                      "If you want this backend, install MakeMKV following the Linux instructions on "
                      "makemkv.com, or run scripts/install-makemkv.sh from the bdrip repository.")]
    probe = MakeMKVBackend().probe()
    if probe.key_problem:
        return [Check("makemkvcon", FAIL, f"{probe.version or 'installed'}: {probe.key_problem}",
                      "Enter the current key in MakeMKV's own UI (Help > Register) or in ~/.MakeMKV/settings.conf "
                      "(app_Key = \"...\"). bdrip does not manage MakeMKV keys.")]
    if not probe.ok:
        return [Check("makemkvcon", WARN, f"installed but not working: {probe.detail}")]
    return [Check("makemkvcon", OK, probe.version or "working")]


def check_libaacs(family: str | None) -> list[Check]:
    checks = []
    for lib, tool_key, need in (("aacs", "libaacs", "AACS-protected discs"), ("bdplus", "libbdplus", "BD+ discs")):
        found = ctypes.util.find_library(lib)
        if found:
            checks.append(Check(tool_key, OK, found))
        else:
            checks.append(Check(tool_key, WARN if lib == "aacs" else INFO,
                                f"not found; the libbluray backend cannot read {need}",
                                install_hint(tool_key, family)))
    kdb = keydb_path()
    if kdb.exists():
        checks.append(Check("libaacs KEYDB.cfg", OK, str(kdb)))
    else:
        checks.append(Check("libaacs KEYDB.cfg", INFO, f"{kdb} not present",
                            "Without it libaacs cannot open most commercial discs; the MakeMKV backend may work "
                            "instead. bdrip does not provide key files."))
    return checks


def backend_summary(checks: list[Check]) -> Check:
    from .backends.libbluray import LibblurayBackend

    lb_ok, lb_detail = LibblurayBackend().available()
    mk = next((c for c in checks if c.name == "makemkvcon"), None)
    usable = []
    if lb_ok:
        usable.append("libbluray")
    if mk and mk.status == OK:
        usable.append("makemkv")
    if not usable:
        return Check("backends", FAIL, f"no usable backend (libbluray: {lb_detail}; makemkv: "
                                       f"{mk.detail if mk else 'not checked'})",
                     "Install ffmpeg and libbluray's tools, or MakeMKV.")
    default = "makemkv" if "makemkv" in usable else "libbluray"
    return Check("backends", OK, f"usable: {', '.join(usable)} (auto picks {default})")


def run_checks() -> list[Check]:
    family = distro_family()
    checks = [Check("distribution", INFO, family or "unknown (install hints are generic)")]
    checks += check_drives()
    try:
        import grp
        import pwd

        try:
            user = pwd.getpwuid(os.getuid()).pw_name
        except KeyError:  # e.g. docker run --user with an id the image doesn't know
            user = f"uid {os.getuid()}"
        # The groups this process has (including docker --group-add ones), not
        # /etc/group, which also lists groups that need a fresh login first.
        groups = set()
        for gid in {os.getgid(), *os.getgroups()}:
            try:
                groups.add(grp.getgrgid(gid).gr_name)
            except KeyError:
                pass
        wanted = [g for g in ("cdrom", "optical") if _group_exists(g)]
        if wanted and not groups & set(wanted):
            checks.append(Check("groups", WARN, f"{user} is not in {' or '.join(wanted)}",
                                f"sudo usermod -aG {wanted[0]} {user}  (then log out and back in)"))
        elif wanted:
            checks.append(Check("groups", OK, f"{user} is in {', '.join(sorted(groups & set(wanted)))}"))
    except ImportError:
        pass
    checks += check_tools(family)
    checks += check_libaacs(family)
    checks += check_makemkv()
    checks.append(backend_summary(checks))
    return checks


def _group_exists(name: str) -> bool:
    import grp

    try:
        grp.getgrnam(name)
        return True
    except KeyError:
        return False
