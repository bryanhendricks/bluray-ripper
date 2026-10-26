"""Common backend interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable

from ..errors import BdripError
from ..models import Disc, Title

# progress(fraction or None, detail text)
ProgressCallback = Callable[[float | None, str], None]


def no_progress(fraction: float | None, detail: str) -> None:
    pass


class Backend(ABC):
    name: str = "?"

    @abstractmethod
    def available(self) -> tuple[bool, str]:
        """(usable, explanation). Must be cheap and must not need a disc."""

    @abstractmethod
    def scan(self, device: str) -> Disc:
        """Enumerate every title on the disc. Raises a BdripError subclass on failure."""

    @abstractmethod
    def rip(self, disc: Disc, title: Title, workdir: Path, progress: ProgressCallback = no_progress) -> Path:
        """Rip one title into ``workdir`` and return the path of the produced MKV."""

    def check_readable(self, disc: Disc) -> BdripError | None:
        """Why this backend can list but not rip ``disc`` (e.g. no decryption), or None."""
        return None

    def probe_streams(self, disc: Disc, title: Title) -> None:
        """Fill ``title.streams`` with per-track detail, if the backend can (may be slow)."""
