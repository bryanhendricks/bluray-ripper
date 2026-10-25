"""Main-feature detection."""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Title

# Titles within this fraction (or this many seconds, whichever is larger) of the
# longest one are considered "similar length" contenders.
SIMILAR_FRACTION = 0.03
SIMILAR_SECONDS = 120
# This many similar-length contenders strongly suggests decoy playlists.
DECOY_THRESHOLD = 5


@dataclass
class MainFeature:
    title: Title | None  # best guess (always set when any candidate exists)
    ambiguous: bool
    reason: str
    contenders: list[Title] = field(default_factory=list)  # similar-length, de-duplicated, best first


def duplicate_map(titles: list[Title]) -> dict[int, int]:
    """Map title number -> number of the title it duplicates (identical clip sequence).

    The first title (in disc order) of each group is the original. Titles
    without clip information are never considered duplicates.
    """
    first_by_clips: dict[tuple[str, ...], int] = {}
    dupes: dict[int, int] = {}
    for t in titles:
        if not t.clips:
            continue
        key = t.clips
        if key in first_by_clips:
            dupes[t.number] = first_by_clips[key]
        else:
            first_by_clips[key] = t.number
    return dupes


def dedupe(titles: list[Title]) -> list[Title]:
    dupes = duplicate_map(titles)
    return [t for t in titles if t.number not in dupes]


def _rank_key(t: Title) -> tuple:
    return (-(t.chapters or 0), -(t.count("audio") or 0), -(t.count("subtitle") or 0), -t.duration, t.number)


def detect_main_feature(titles: list[Title], min_length: float = 20 * 60) -> MainFeature:
    if not titles:
        return MainFeature(None, True, "the disc has no titles")
    eligible = [t for t in titles if t.duration >= min_length] or list(titles)
    unique = dedupe(eligible)
    longest = max(unique, key=lambda t: t.duration)
    window = max(longest.duration * SIMILAR_FRACTION, SIMILAR_SECONDS)
    contenders = sorted((t for t in unique if longest.duration - t.duration <= window), key=_rank_key)

    if len(contenders) == 1:
        return MainFeature(longest, False, "longest title", contenders)

    best = contenders[0]
    clip_sets = {frozenset(t.clips) for t in contenders if t.clips}
    if len(contenders) >= DECOY_THRESHOLD:
        reason = (f"{len(contenders)} playlists of nearly the same length: this disc probably uses decoy "
                  f"playlists to hide the real one")
    elif len(clip_sets) == 1 and all(t.clips for t in contenders):
        reason = f"{len(contenders)} playlists use the same clips in a different order (decoys?)"
    else:
        reason = f"{len(contenders)} titles of similar length (different cuts, languages or decoys?)"
    return MainFeature(best, True, reason, contenders)


def play_all_numbers(titles: list[Title]) -> set[int]:
    """Numbers of "play all" playlists: titles made up entirely of the clips of
    two or more other (shorter) titles, as on TV discs."""
    out = set()
    for t in titles:
        if len(t.clips) < 2:
            continue
        parts = [o for o in titles if o is not t and o.clips and len(o.clips) < len(t.clips)
                 and set(o.clips) <= set(t.clips)]
        covered = set().union(*(set(o.clips) for o in parts)) if parts else set()
        if len(parts) >= 2 and covered >= set(t.clips):
            out.add(t.number)
    return out


def titles_over(titles: list[Title], min_length: float) -> list[Title]:
    """Every distinct title at least ``min_length`` long, minus "play all"
    playlists (for --all on TV discs)."""
    candidates = [t for t in dedupe(titles) if t.duration >= min_length]
    play_all = play_all_numbers(candidates)
    return [t for t in candidates if t.number not in play_all]
