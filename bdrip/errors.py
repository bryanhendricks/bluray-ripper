"""Structured errors. Every error carries a human-readable hint with next steps."""

from __future__ import annotations


class BdripError(Exception):
    exit_code = 1

    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.hint = hint


class ConfigError(BdripError):
    exit_code = 2


class SelectionError(BdripError):
    """No title matched, or the main feature is ambiguous and no choice was made."""

    exit_code = 2


class NoDriveError(BdripError):
    exit_code = 3


class NoDiscError(BdripError):
    exit_code = 3


class DevicePermissionError(BdripError):
    exit_code = 4


class DecryptionError(BdripError):
    """The libbluray stack cannot decrypt this disc."""

    exit_code = 5


class MakeMKVKeyError(BdripError):
    """MakeMKV reports an expired evaluation period, key, or too-old version."""

    exit_code = 6


class ReadError(BdripError):
    """Read error on the disc (scratches, dirt). `position` is seconds into the title, if known."""

    exit_code = 7

    def __init__(self, message: str, hint: str | None = None, position: str | None = None):
        super().__init__(message, hint)
        self.position = position


class InsufficientSpaceError(BdripError):
    exit_code = 8


class VerificationError(BdripError):
    exit_code = 9


class BackendUnavailableError(BdripError):
    exit_code = 10


class ToolNotFoundError(BdripError):
    exit_code = 10

    def __init__(self, tool: str, hint: str | None = None):
        super().__init__(f"required program not found: {tool}", hint or "Run 'bdrip doctor' to see what is missing.")
        self.tool = tool


class ToolTimeoutError(BdripError):
    def __init__(self, args: list[str], timeout: float):
        super().__init__(f"{args[0]} did not finish within {timeout:.0f}s")
        self.args_list = args


class ToolFailedError(BdripError):
    def __init__(self, result, message: str | None = None, hint: str | None = None):
        tail = "\n".join((result.stderr or result.stdout or "").strip().splitlines()[-10:])
        msg = message or f"{result.args[0]} exited with status {result.returncode}"
        if tail:
            msg += "\n" + "\n".join("    " + line for line in tail.splitlines())
        super().__init__(msg, hint)
        self.result = result
