"""The single choke point for running external programs.

All modules call ``proc.run`` / ``proc.stream`` / ``proc.which`` through the
module (``from bdrip import proc``) so tests can monkeypatch them.
"""

from __future__ import annotations

import collections
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .errors import ToolFailedError, ToolNotFoundError, ToolTimeoutError

_LINE_SPLIT = re.compile(rb"\r\n|\r|\n")


@dataclass
class Result:
    args: list[str]
    returncode: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    stdout_tail: list[str] = field(default_factory=list)


def which(name: str) -> str | None:
    return shutil.which(name)


def run(args: list[str], *, timeout: float = 60, check: bool = True) -> Result:
    """Run a program to completion and capture its output."""
    exe = which(args[0])
    if exe is None:
        raise ToolNotFoundError(args[0])
    try:
        cp = subprocess.run(
            [exe, *args[1:]],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise ToolTimeoutError(list(args), timeout) from exc
    result = Result(list(args), cp.returncode, cp.stdout, cp.stderr)
    if check and cp.returncode != 0:
        raise ToolFailedError(result)
    return result


def stream(
    args: list[str],
    on_line: Callable[[str], None],
    *,
    idle_timeout: float | None = None,
    tail_lines: int = 200,
) -> Result:
    """Run a long-lived program, calling ``on_line`` for every stdout line.

    Lines are split on ``\\n`` and ``\\r`` so carriage-return progress output
    (HandBrakeCLI) is delivered too. Stderr is collected in the background and
    the last ``tail_lines`` lines are returned for error classification.

    If ``idle_timeout`` seconds pass without any output the child is killed and
    ``Result.timed_out`` is set. On any exception (including Ctrl-C) the child
    is terminated before the exception propagates. The return code is not
    checked; callers classify failures themselves.
    """
    exe = which(args[0])
    if exe is None:
        raise ToolNotFoundError(args[0])

    proc = subprocess.Popen(
        [exe, *args[1:]],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    stderr_tail: collections.deque[str] = collections.deque(maxlen=tail_lines)
    stdout_tail: collections.deque[str] = collections.deque(maxlen=tail_lines)
    last_activity = [time.monotonic()]
    timed_out = threading.Event()

    def read_stderr() -> None:
        assert proc.stderr is not None
        for raw in proc.stderr:
            last_activity[0] = time.monotonic()
            stderr_tail.append(raw.decode("utf-8", "replace").rstrip("\r\n"))

    def watchdog() -> None:
        while proc.poll() is None:
            if time.monotonic() - last_activity[0] > idle_timeout:
                timed_out.set()
                _terminate(proc)
                return
            time.sleep(1)

    err_thread = threading.Thread(target=read_stderr, daemon=True)
    err_thread.start()
    if idle_timeout:
        threading.Thread(target=watchdog, daemon=True).start()

    try:
        assert proc.stdout is not None
        buf = b""
        while True:
            chunk = proc.stdout.read1(65536)
            if not chunk:
                break
            last_activity[0] = time.monotonic()
            buf += chunk
            parts = _LINE_SPLIT.split(buf)
            buf = parts.pop()
            for part in parts:
                if part:
                    line = part.decode("utf-8", "replace")
                    stdout_tail.append(line)
                    on_line(line)
        if buf:
            line = buf.decode("utf-8", "replace")
            stdout_tail.append(line)
            on_line(line)
        proc.wait()
    except BaseException:
        _terminate(proc)
        raise
    finally:
        err_thread.join(timeout=5)

    return Result(
        list(args),
        proc.returncode,
        stdout="\n".join(stdout_tail),
        stderr="\n".join(stderr_tail),
        timed_out=timed_out.is_set(),
        stdout_tail=list(stdout_tail),
    )


def _terminate(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def version_line(args: list[str], timeout: float = 15) -> str | None:
    """Return the first non-empty output line of a ``--version`` style call, or None."""
    try:
        res = run(args, timeout=timeout, check=False)
    except (ToolNotFoundError, ToolTimeoutError, OSError):
        return None
    for line in (res.stdout + "\n" + res.stderr).splitlines():
        if line.strip():
            return line.strip()
    return None


__all__ = ["Result", "which", "run", "stream", "version_line", "ToolFailedError"]
