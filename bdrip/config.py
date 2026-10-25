"""~/.config/bdrip/config.toml loading and defaults."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field, fields
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

from .errors import ConfigError
from .units import parse_length

BACKENDS = ("auto", "libbluray", "makemkv")
FALLBACK_POLICIES = ("ask", "always", "never")
ENCODERS = ("auto", "handbrake", "ffmpeg")


@dataclass
class CompressConfig:
    encoder: str = "auto"  # auto | handbrake | ffmpeg
    video_codec: str = "x265_10bit"  # HandBrake encoder name; mapped for ffmpeg
    quality: float = 21  # RF (HandBrake) / CRF (ffmpeg)
    preset: str = "slow"
    aac_stereo: bool = True  # add an AAC stereo compatibility track
    aac_bitrate: int = 160  # kbit/s
    suffix: str = " - x265"  # appended to the file stem of the compressed copy
    delete_source: bool = False
    extra_args: list[str] = field(default_factory=list)


@dataclass
class Config:
    backend: str = "auto"
    device: str = "/dev/sr0"
    output_dir: str = "~/Videos/Movies"
    min_length: str = "20m"  # minimum length for --all and main-feature candidates
    scan_min_length: str = "2m"  # shorter titles are hidden by `bdrip scan`
    movie_template: str = "{name}/{name}"
    multi_template: str = "{name}/{name} - t{number:02d}"
    tv_template: str = "{title}/Season {season:02d}/{title} - S{season:02d}E{episode:02d}"
    eject: bool = True
    fallback: str = "ask"  # retry with the other backend: ask | always | never
    read_retries: int = 1
    verify: bool = True
    verify_tolerance_seconds: float = 5.0
    verify_tolerance_percent: float = 1.0
    size_estimate_mbps: float = 40.0  # used where the backend gives no size (libbluray)
    compress_by_default: bool = False
    compress: CompressConfig = field(default_factory=CompressConfig)

    @property
    def output_path(self) -> Path:
        return Path(os.path.expandvars(self.output_dir)).expanduser()

    @property
    def min_length_seconds(self) -> float:
        return parse_length(self.min_length)

    @property
    def scan_min_length_seconds(self) -> float:
        return parse_length(self.scan_min_length)


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "bdrip" / "config.toml"


def load(path: Path | None = None) -> Config:
    path = path or config_path()
    if not path.exists():
        return Config()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"cannot read config {path}: {exc}", "Fix the file or delete it to use defaults.") from exc
    return from_dict(data, source=str(path))


def from_dict(data: dict, source: str = "config") -> Config:
    data = dict(data)
    compress_data = data.pop("compress", {}) or {}
    if not isinstance(compress_data, dict):
        raise ConfigError(f"{source}: [compress] must be a table")
    cfg = Config(**_checked(Config, data, source, skip={"compress"}))
    cfg.compress = CompressConfig(**_checked(CompressConfig, compress_data, f"{source} [compress]"))
    validate(cfg, source)
    return cfg


def _checked(cls, data: dict, source: str, skip: set[str] = frozenset()) -> dict:
    known = {f.name: f for f in fields(cls) if f.name not in skip}
    unknown = sorted(set(data) - set(known))
    if unknown:
        raise ConfigError(f"{source}: unknown setting(s): {', '.join(unknown)}")
    out = {}
    for key, value in data.items():
        default = getattr(cls(), key)
        if isinstance(default, bool):
            ok = isinstance(value, bool)
        elif isinstance(default, (int, float)):
            ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        elif isinstance(default, list):
            ok = isinstance(value, list) and all(isinstance(v, str) for v in value)
        else:
            ok = isinstance(value, str)
        if not ok:
            raise ConfigError(f"{source}: {key} should be {type(default).__name__}, got {value!r}")
        out[key] = value
    return out


def validate(cfg: Config, source: str = "config") -> None:
    if cfg.backend not in BACKENDS:
        raise ConfigError(f"{source}: backend must be one of {', '.join(BACKENDS)}")
    if cfg.fallback not in FALLBACK_POLICIES:
        raise ConfigError(f"{source}: fallback must be one of {', '.join(FALLBACK_POLICIES)}")
    if cfg.compress.encoder not in ENCODERS:
        raise ConfigError(f"{source}: compress.encoder must be one of {', '.join(ENCODERS)}")
    for key in ("min_length", "scan_min_length"):
        try:
            parse_length(getattr(cfg, key))
        except ValueError as exc:
            raise ConfigError(f"{source}: {key}: {exc}") from exc
    if cfg.read_retries < 0:
        raise ConfigError(f"{source}: read_retries must be >= 0")


DEFAULT_CONFIG_TOML = """\
# bdrip configuration. All settings are optional; shown values are the defaults.

backend = "auto"              # auto | libbluray | makemkv
device = "/dev/sr0"
output_dir = "~/Videos/Movies"
min_length = "20m"            # minimum length for --all and main-feature candidates
scan_min_length = "2m"        # 'bdrip scan' hides shorter titles
movie_template = "{name}/{name}"                     # {name} = "Title (Year)"
multi_template = "{name}/{name} - t{number:02d}"     # several titles from one disc
tv_template = "{title}/Season {season:02d}/{title} - S{season:02d}E{episode:02d}"
eject = true
fallback = "ask"              # retry with the other backend if a disc won't open: ask | always | never
read_retries = 1              # extra attempts after a read error
verify = true
verify_tolerance_seconds = 5.0
verify_tolerance_percent = 1.0
size_estimate_mbps = 40.0     # assumed bitrate when the backend reports no size
compress_by_default = false

[compress]
encoder = "auto"              # auto (HandBrakeCLI if installed, else ffmpeg) | handbrake | ffmpeg
video_codec = "x265_10bit"
quality = 21                  # RF / CRF
preset = "slow"
aac_stereo = true             # add an AAC stereo compatibility track
aac_bitrate = 160
suffix = " - x265"
delete_source = false
extra_args = []
"""
