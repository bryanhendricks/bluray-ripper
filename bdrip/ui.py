"""Terminal interaction: prompts and the progress bar."""

from __future__ import annotations

import shutil
import sys
import time

from .units import format_hms


class UI:
    def __init__(self, assume_yes: bool = False, interactive: bool | None = None, out=None):
        self.out = out or sys.stderr
        self.assume_yes = assume_yes
        self.interactive = sys.stdin.isatty() if interactive is None else interactive

    def info(self, msg: str) -> None:
        print(msg, file=self.out, flush=True)

    def warn(self, msg: str) -> None:
        print(f"warning: {msg}", file=self.out, flush=True)

    def confirm(self, question: str, default: bool = False) -> bool:
        """Yes with --yes; the default when non-interactive; otherwise ask."""
        if self.assume_yes:
            return True
        if not self.interactive:
            return default
        suffix = " [Y/n] " if default else " [y/N] "
        answer = input(question + suffix).strip().lower()
        return default if not answer else answer in ("y", "yes")

    def ask(self, question: str, default: str) -> str:
        if self.assume_yes or not self.interactive:
            return default
        answer = input(f"{question} [{default}]: ").strip()
        return answer or default

    def progress(self, label: str) -> "ProgressBar":
        return ProgressBar(label, self.out)


class ProgressBar:
    """A one-line bar with ETA on a TTY; occasional log lines otherwise."""

    def __init__(self, label: str, out=None):
        self.label = label
        self.out = out or sys.stderr
        self.tty = getattr(self.out, "isatty", lambda: False)()
        self.start = time.monotonic()
        self.last_draw = 0.0
        self.last_logged_pct = -10
        self.fraction = 0.0

    def __call__(self, fraction: float | None, detail: str = "") -> None:
        if fraction is None:
            return
        self.fraction = max(0.0, min(fraction, 1.0))
        now = time.monotonic()
        if self.tty:
            if now - self.last_draw < 0.2 and self.fraction < 1.0:
                return
            self.last_draw = now
            self.out.write("\r" + self.render(now, detail))
            self.out.flush()
        else:
            pct = int(self.fraction * 100)
            if pct >= self.last_logged_pct + 10:
                self.last_logged_pct = pct - pct % 10
                print(f"{self.label}: {pct}% {self.eta_text(now)}", file=self.out, flush=True)

    def eta_text(self, now: float) -> str:
        elapsed = now - self.start
        if self.fraction <= 0.005 or elapsed < 3:
            return "ETA --:--:--"
        return "ETA " + format_hms(elapsed * (1 - self.fraction) / self.fraction)

    def render(self, now: float, detail: str = "") -> str:
        width = shutil.get_terminal_size((80, 20)).columns
        tail = f" {self.fraction * 100:5.1f}%  {self.eta_text(now)}" + (f"  {detail}" if detail else "")
        head = f"{self.label} "
        bar_w = max(10, min(40, width - len(head) - len(tail) - 3))
        filled = int(bar_w * self.fraction)
        line = f"{head}[{'#' * filled}{'.' * (bar_w - filled)}]{tail}"
        return line[: width - 1].ljust(width - 1)

    def done(self, message: str = "") -> None:
        elapsed = format_hms(time.monotonic() - self.start)
        if self.tty:
            self.out.write("\r" + " " * (shutil.get_terminal_size((80, 20)).columns - 1) + "\r")
        print(f"{self.label}: {message or 'done'} in {elapsed}", file=self.out, flush=True)
