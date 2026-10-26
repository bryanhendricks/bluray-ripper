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


# A playlist stitched from many tiny clips (a menu loop repeated for hours, e.g.
# 408 clips averaging 20 s on a real disc) is never the main feature.
LOOP_MIN_CLIPS = 50
LOOP_MAX_AVG_CLIP = 30.0  # seconds


def is_loop(t: Title) -> bool:
    n = t.n_clips or 0
    return n >= LOOP_MIN_CLIPS and t.duration / n < LOOP_MAX_AVG_CLIP


def _rank_key(t: Title, hint: int | None) -> tuple:
    return (t.number != hint, -(t.chapters or 0), -(t.count("audio") or 0), -(t.count("subtitle") or 0),
            -t.duration, t.number)


def detect_main_feature(titles: list[Title], min_length: float = 20 * 60, hint: int | None = None) -> MainFeature:
    """Pick the main feature. ``hint`` is the enumerator's own guess (libbluray's
    "Main title"), used only to order similar-length contenders."""
    if not titles:
        return MainFeature(None, True, "the disc has no titles")
    eligible = ([t for t in titles if t.duration >= min_length and not is_loop(t)]
                or [t for t in titles if not is_loop(t)] or list(titles))
    unique = dedupe(eligible)
    longest = max(unique, key=lambda t: t.duration)
    window = max(longest.duration * SIMILAR_FRACTION, SIMILAR_SECONDS)
    contenders = sorted((t for t in unique if longest.duration - t.duration <= window),
                        key=lambda t: _rank_key(t, hint))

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


# Without clip ids (libbluray 1.4), a "play all" playlist is recognised as one
# whose clip count and length equal the sum of some shorter titles'.
PLAY_ALL_MIN_PART = 30  # seconds; menus and bumpers below this are ignored as parts
PLAY_ALL_TOLERANCE = (10.0, 0.01)  # seconds, fraction: whichever is larger


def _sums_to(target_clips: int, target_secs: float, parts: list[Title]) -> bool:
    """Is there a subset of >= 2 ``parts`` whose clip counts sum to
    ``target_clips`` and whose durations sum to ``target_secs`` (within tolerance)?"""
    tol = max(PLAY_ALL_TOLERANCE[0], target_secs * PLAY_ALL_TOLERANCE[1])
    limit = int(target_secs + tol)
    # reachable[(clips, n_parts capped at 2)] = set of whole-second duration sums
    reachable: dict[tuple[int, int], set[int]] = {(0, 0): {0}}
    for part in parts:
        c, d = part.n_clips or 0, int(round(part.duration))
        if not c or c > target_clips:
            continue
        for (clips, n), durs in list(reachable.items()):
            if clips + c > target_clips:
                continue
            key = (clips + c, min(n + 1, 2))
            new = {x + d for x in durs if x + d <= limit}
            if new:
                reachable.setdefault(key, set()).update(new)
    return any(abs(x - target_secs) <= tol for x in reachable.get((target_clips, 2), ()))


def play_all_numbers(titles: list[Title]) -> set[int]:
    """Numbers of "play all" playlists: titles made up of the clips of two or
    more other (shorter) titles, as on TV discs and extras menus."""
    out = set()
    for t in titles:
        if (t.n_clips or 0) < 2:
            continue
        if t.clips:
            parts = [o for o in titles if o is not t and o.clips and len(o.clips) < len(t.clips)
                     and set(o.clips) <= set(t.clips)]
            covered = set().union(*(set(o.clips) for o in parts)) if parts else set()
            if len(parts) >= 2 and covered >= set(t.clips):
                out.add(t.number)
        else:
            parts = [o for o in titles if o is not t and not o.clips and o.n_clips
                     and o.n_clips < t.n_clips and PLAY_ALL_MIN_PART <= o.duration < t.duration]
            if len(parts) >= 2 and _sums_to(t.n_clips, t.duration, parts):
                out.add(t.number)
    return out


def titles_over(titles: list[Title], min_length: float) -> list[Title]:
    """Every distinct title at least ``min_length`` long, minus "play all"
    playlists (for --all on TV discs)."""
    candidates = [t for t in dedupe(titles) if t.duration >= min_length]
    play_all = play_all_numbers(candidates)
    return [t for t in candidates if t.number not in play_all]
