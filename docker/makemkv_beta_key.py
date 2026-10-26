#!/usr/bin/env python3
"""Fetch MakeMKV's current free beta key from the official forum and write it
into MakeMKV's settings.conf.

MakeMKV's developer posts the beta key, free while MakeMKV is in beta, at
https://forum.makemkv.com/forum/viewtopic.php?f=5&t=1053 and updates it about
every couple of months. The approach follows jlesage/docker-makemkv's
makemkv-update-beta-key (MIT licence), with stricter parsing: only text in the
key format is accepted, and the settings file is rewritten line by line.

Usage: makemkv_beta_key.py [--settings PATH] [--key KEY] [--url URL] [--print]
Exit codes: 0 key written (or printed), 1 fetch failed, 2 no key on the page.
"""

from __future__ import annotations

import argparse
import html
import os
import re
import sys
import tempfile
import urllib.request
from pathlib import Path

FORUM_URL = "https://forum.makemkv.com/forum/viewtopic.php?f=5&t=1053"
KEY_RE = re.compile(r"T-[A-Za-z0-9@_-]{20,200}")
_ANCHORED_RE = re.compile(r"current beta key is.*?<code>(.*?)</code>", re.I | re.S)
_CODE_RE = re.compile(r"<code>(.*?)</code>", re.I | re.S)
_VALID_RE = re.compile(r"valid until ([^<.]{3,60})", re.I)
_APP_KEY_LINE = re.compile(r"^\s*app_Key\s*=")


class NoKeyFound(Exception):
    """No usable key on the page."""


def extract_key(page: str) -> str:
    """The beta key from the forum page's HTML.

    Prefers the code block after "The current beta key is", then any code
    block. Raises NoKeyFound if no block holds exactly one key-shaped string.
    """
    blocks = [m.group(1) for m in _ANCHORED_RE.finditer(page)] + _CODE_RE.findall(page)
    for block in blocks:
        text = html.unescape(re.sub(r"<[^>]+>", "", block)).strip()
        if KEY_RE.fullmatch(text):
            return text
    raise NoKeyFound("no beta key found on the forum page (has the page layout changed?)")


def valid_until(page: str) -> str | None:
    m = _VALID_RE.search(page)
    return m.group(1).strip() if m else None


def fetch(url: str = FORUM_URL, timeout: float = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "bdrip-docker (makemkv beta key)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https URL
        return resp.read().decode("utf-8", "replace")


def set_key(settings: Path, key: str) -> bool:
    """Write app_Key into settings.conf, keeping its other lines. Returns True if it changed."""
    if not KEY_RE.fullmatch(key):
        raise ValueError("refusing to write a key that doesn't look like a MakeMKV key")
    lines = settings.read_text(encoding="utf-8").splitlines() if settings.exists() else []
    new_line = f'app_Key = "{key}"'
    kept = [ln for ln in lines if not _APP_KEY_LINE.match(ln)]
    if new_line in lines and len(kept) == len(lines) - 1:
        return False
    settings.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=settings.parent, prefix=".settings.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(kept + [new_line]) + "\n")
        os.replace(tmp, settings)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--settings", type=Path, default=Path.home() / ".MakeMKV" / "settings.conf")
    ap.add_argument("--key", help="write this key instead of fetching the beta key")
    ap.add_argument("--url", default=FORUM_URL)
    ap.add_argument("--print", action="store_true", help="print the key instead of writing it")
    args = ap.parse_args(argv)

    if args.key:
        key, note = args.key.strip(), "given key"
    else:
        try:
            page = fetch(args.url)
        except OSError as exc:
            print(f"error: could not fetch {args.url}: {exc}", file=sys.stderr)
            return 1
        try:
            key = extract_key(page)
        except NoKeyFound as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        until = valid_until(page)
        note = "MakeMKV beta key" + (f", valid until {until}" if until else "")

    if args.print:
        print(key)
        return 0
    try:
        changed = set_key(args.settings, key)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"{note}: {'written to' if changed else 'already in'} {args.settings}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
